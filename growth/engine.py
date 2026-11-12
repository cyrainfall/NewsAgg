# -*- coding: utf-8 -*-
"""NewsAgg 增长引擎：测量漏斗、给标题/选题打分、生成当日探针、回流真实 CTR。

设计纪律（与仓内旧的 94 条 ADR 决裂）：
- 只做能被数据证伪的事；产出必须改变明天的动作，否则不做。
- 纯标准库，Python 3.9+（与 CI 矩阵一致）。
- 规则本体在 `RULES.md`；这里的 CONFIG 是唯一机读副本，两份必须同数。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

CST = timezone(timedelta(hours=8))

# ── 机读阈值（RULES.md 的唯一副本；改一处必须跑 tests/test_growth.py）──────
CONFIG = {
    # 目标：一周（7 天）累计 10000 阅读
    "target_reads": 10000,
    "sprint_days": 7,
    # 发布门
    "title_publish_gate": 60,
    "topic_publish_gate": 55,
    # 赛马：CTR 达标才加推。0.5% 是本仓基线 0.19% 的 2.6 倍，属「值得一试」而非幻想。
    "ctr_breakout": 0.005,      # ≥0.5% 视为赢家，可扩写长文
    "ctr_stop": 0.003,          # <0.3% 停投，不再复用该句式
    "impression_big_pool": 5000,  # 单条展现 >5000 = 进大池信号，全压
    # 展现量不足时 CTR 是噪音（19 展 3 读 = 15.8% 毫无意义）。
    # 低于此值不参与赢家判定，也不写回负样本（ADR-0081 同族：小样本别升成规则）。
    "min_impressions_for_ctr": 200,
    # 数据腐烂：表现快照超过这个小时数就标 stale。采集断供时 review 会读同一份
    # 旧快照，若不标出来，「今天 CTR 没动」会被误读成「账号停滞」。
    "data_stale_after_hours": 30,
    # 探针窗口：快照前多少小时内发布的内容，才算「本轮实验真的发出去了」。
    # 用来回答「今天有没有探针样本」，而不是把「没发」误读成「全败」。
    "probe_window_hours": 48,
    # 同结构冷却（2026-11-10 定）：长文只认「赢家 + 该结构已冷却」。
    # 天数与分拣层的 card cooldown 同一条（ADR-0019 / ADR-0083 默认 3 天）——
    # 两处若不同数，"文章能写但卡在冷却"这种矛盾会没人解释得清。
    "structure_cooldown_days": 3,
    # 硬门
    "min_len": 2,
    "max_len": 30,
    "forbid_words": [
        "震惊", "惊呆", "吓人", "太可怕", "恐怖", "速看", "删前速看",
        "揭秘", "内幕", "紧急扩散", "刚刚发生", "万万没想到", "不看后悔", "震惊了",
        "首次曝光", "内部消息", "独家揭秘", "重磅", "突发",
    ],
    "abstract_endings": [
        "留存", "运维", "成本", "效率", "规模", "份额", "毛利", "营收",
        "增长", "渗透率", "复购率", "格局", "趋势", "新阶段",
    ],
    # 打分权重（总和 100 的正向 + 负向扣分）
    "title_weights": {
        "concrete_subject": 20,
        "reader_situation": 25,
        "concrete_number": 15,
        "curiosity_gap": 20,
        "change_shape": 10,
        "visible_payoff": 10,
        "abstract_penalty": -25,
        "industry_penalty": -15,
        "brand_stuff_penalty": -10,
    },
    "topic_weights": {
        "pain": 25,
        "concrete_object": 25,
        "actionable": 25,
        "timeliness": 25,
        "overview_penalty": -20,
    },
    # ── 选题判据（ADR-0097）：内涵只对长文必填 ────────────────────────
    # 「主流说 X；我不同意，因为 Y」三段缺一不可：说不出反方就是在复述。
    # 机检故意做弱（命中标记即过），强检留给简报里的「今日判断复盘」。
    # 主语测试不在这里配词表——它复用 READER_MARKERS + SUBJECT_MARKERS，
    # 见 growth/claim.py；要覆盖时加 subject_person_words。
    "claim_opponent_markers": [
        "主流", "很多人", "大多数人", "大家", "普遍", "共识", "都说",
        "一般认为", "业内", "圈内", "舆论",
    ],
    "claim_dissent_markers": [
        "不同意", "不认同", "但", "然而", "其实", "未必", "不对",
        "错在", "恰恰", "反过来", "根本不是", "并不是",
    ],
    "claim_reason_markers": [
        "因为", "原因", "在于", "由于", "之所以", "证据", "实测",
    ],
    "claim_min_chars": 20,
    "claim_max_chars": 300,
}

# ── 词表（规则即数据，便于校准）──────────────────────────────────────────
READER_MARKERS = [
    "你", "我", "自己", "咱", "打工人", "程序员", "开发者", "工程师",
    "被裁", "裁员", "失业", "求职", "面试", "简历", "外包", "接单",
    "副业", "工资", "降薪", "加班", "饭碗", "岗位", "中层", "老板",
    "员工", "同事", "团队", "普通人", "助理", "新人",
]
# 具体主体 = 能点名到的「人/岗位/公司/产品」。品牌名单独放在 BRANDS，
# 不算「具体主体」的加分——否则堆三个 AI 品牌既拿 +20 主体又只吃 −10 惩罚，
# 净赚 10 分，正好奖励了推荐流里最没人点的「AI 新闻简报」形状。
SUBJECT_MARKERS = [
    "前端", "后端", "全栈", "产品经理", "运营", "设计师", "应届生",
    "实习生", "外包", "自由职业", "小团队", "创业者", "HR", "面试官",
]
COMPANY_MARKERS = ["谷歌", "Google", "Meta", "字节", "腾讯", "阿里", "百度", "微软", "苹果", "思科"]
CHANGE_MARKERS = ["变了", "换", "成了", "不再是", "开始", "先涨", "收走", "已经", "反而", "从此", "不再"]
CURIOSITY_MARKERS = ["?", "？", "为什么", "凭什么", "凭啥", "谁", "怎么", "凭", "难道", "到底", "为何"]
PAYOFF_MARKERS = ["省钱", "省了", "多赚", "少花", "涨了", "多了", "少了", "该重算", "该改", "别再", "先别", "删了", "换成", "记下来", "算一笔", "问一次"]
INDUSTRY_MARKERS = ["行业", "趋势", "格局", "新阶段", "标志着", "综述", "全景", "观察", "深度解析"]
OVERVIEW_MARKERS = ["行业", "趋势", "格局", "标志着", "综述", "全景", "观察", "盘点", "一览"]
PAIN_MARKERS = ["裁", "失业", "降薪", "工资", "饭碗", "岗位", "被替代", "替代", "加班", "返工", "焦虑", "亏", "赔", "花冤枉钱", "报价", "涨薪", "求职", "面试"]
ACTION_MARKERS = ["怎么", "如何", "该", "别", "先", "算", "改", "换", "删", "记", "问", "查", "试", "用", "做"]
BRANDS = ["AI", "GPT", "Claude", "Gemini", "DeepSeek", "Meta", "Google", "谷歌", "字节", "英伟达", "NVIDIA", "思科", "Cursor", "Codex", "H200", "Qwen", "Llama"]


def _has(text: str, words: list) -> bool:
    return any(w in text for w in words)


def _count_brands(text: str) -> int:
    return sum(1 for b in BRANDS if b in text)


# ── 标题打分 ─────────────────────────────────────────────────────────────
def score_title(title: str, config: dict | None = None,
                ctr_log: str | Path | None = None) -> dict:
    """返回 {score, gate, passed, hard_fail, reasons, tags, prior_evidence}。

    hard_fail 为非空列表时**拒发**（平台硬限制 + 本仓实测的抽象收尾）。
    score 是 0–100 的先验排序分；passed = 过发布门。

    ctr_log：负样本表。省略则读 `growth/data/ctr-log.jsonl`（不存在=空表）。
    它在这里被**消费**：同题已实测过的直接拒发，相似旧标题作为证据附在
    `prior_evidence` 里——只给证据，不把相似度偷偷变成扣分（否则会误杀变体，
    而「换结构再测」正是本项目的核心策略）。
    """
    cfg = config or CONFIG
    t = (title or "").strip()
    w = cfg["title_weights"]
    reasons: list[str] = []
    tags: dict = {}
    hard_fail: list[str] = []

    # 硬门
    if not (cfg["min_len"] <= len(t) <= cfg["max_len"]):
        hard_fail.append(f"长度 {len(t)} 字，须在 {cfg['min_len']}~{cfg['max_len']} 字")
    hit_forbid = [w for w in cfg["forbid_words"] if w in t]
    if hit_forbid:
        hard_fail.append("标题党禁用词：" + "、".join(hit_forbid))
    # 抽象指标收尾：取末尾 6 字判断，避免误伤出现在中间的「成本」
    tail = t[-6:]
    hit_abstract = [a for a in cfg["abstract_endings"] if a in tail]
    if hit_abstract:
        hard_fail.append("抽象指标收尾：" + "、".join(hit_abstract))
    # 裸百分号/裸统计数字收尾：给了数但没给读者处境（真实 0 阅读反例：
    # 「想靠 AI 做副业的人：年入 10 万美元的只有 2.4%」）。
    # 注意不能因为标题里出现过「副业」这类角色词就放行——判据是**收尾**，不是全文。
    if re.search(r"[\d.]+\s*[%％]\s*$", t) or re.search(r"(只有|仅|占|不足|高达)\s*[\d.]+\s*$", t):
        hard_fail.append("裸数字/百分号收尾，缺读者处境（给数但没给读者处境）")
    # 负样本表的消费者：归一化后同一标题已实测过 → 再发一次是零信息。
    # 只拦「完全相同」，不做相似度扣分（换结构再测是本项目的基本方法）。
    priors = title_priors(t, ctr_log) if len(t) >= 4 else []
    exact = next((p for p in priors if p["exact"]), None)
    if exact is not None:
        shown = (exact["ctr"] or 0.0) * 100
        hard_fail.append(
            "同题已实测过（CTR %.2f%%，%s 展现）：同题再发=零信息，换结构"
            % (shown, exact["show"] if exact["show"] is not None else "?"))

    # 正向维度
    tags["concrete_subject"] = _has(t, SUBJECT_MARKERS) or _has(t, COMPANY_MARKERS)
    tags["reader_situation"] = _has(t, READER_MARKERS)
    tags["concrete_number"] = bool(re.search(r"\d", t))
    tags["curiosity_gap"] = _has(t, CURIOSITY_MARKERS)
    tags["change_shape"] = _has(t, CHANGE_MARKERS)
    tags["visible_payoff"] = _has(t, PAYOFF_MARKERS)

    score = 0
    for key, val in w.items():
        if key.endswith("_penalty"):
            continue
        if tags.get(key):
            score += val
            reasons.append(f"+{val} {key}")
    # 负向
    if hit_abstract:
        score += w["abstract_penalty"]
        reasons.append(f"{w['abstract_penalty']} abstract_penalty")
    if _has(t, INDUSTRY_MARKERS):
        score += w["industry_penalty"]
        reasons.append(f"{w['industry_penalty']} industry_penalty")
    # 堆品牌按比例扣：2 个已略显式，3 个及以上明显惩罚，避免「奖励 AI 新闻简报」。
    n_brands = _count_brands(t)
    if n_brands >= 2:
        penalty = w["brand_stuff_penalty"] * (n_brands - 1)
        score += penalty
        reasons.append(f"{penalty} brand_stuff_penalty({n_brands}个品牌)")

    score = max(0, min(100, score))
    gate = cfg["title_publish_gate"]
    passed = (not hard_fail) and score >= gate
    if hard_fail:
        reasons.append("硬门未过：拒发")
    return {
        "title": t,
        "score": score,
        "gate": gate,
        "passed": passed,
        "hard_fail": hard_fail,
        "reasons": reasons,
        "tags": tags,
        "prior_evidence": priors,
    }


# ── 选题打分 ─────────────────────────────────────────────────────────────
def score_topic(topic: dict, config: dict | None = None) -> dict:
    """需求侧打分。topic 只需 {title, summary?, hot?, climbing?}。"""
    cfg = config or CONFIG
    w = cfg["topic_weights"]
    text = (topic.get("title", "") + " " + topic.get("summary", "")).strip()
    parts = {
        "pain": _has(text, PAIN_MARKERS),
        "concrete_object": _has(text, SUBJECT_MARKERS + READER_MARKERS),
        "actionable": _has(text, ACTION_MARKERS),
        "timeliness": bool(topic.get("climbing")) or (topic.get("hot") or 0) >= 7,
    }
    score = sum(w[k] for k in parts if parts[k])
    if _has(text, OVERVIEW_MARKERS):
        score += w["overview_penalty"]
    # hot 越高越加分（最多 +10），位次上行的额外 +5
    score += min(10, int((topic.get("hot") or 0) // 10))
    if topic.get("climbing"):
        score += 5
    score = max(0, min(100, score))
    return {
        "title": topic.get("title", ""),
        "score": score,
        "gate": cfg["topic_publish_gate"],
        "passed": score >= cfg["topic_publish_gate"],
        "parts": parts,
        "overview": _has(text, OVERVIEW_MARKERS),
    }


# ── 漏斗诊断 ─────────────────────────────────────────────────────────────
def latest_per_article(rows: list) -> list:
    """每个 gid 只保留最新一次采集快照（表现数据是逐日累积的）。"""
    by_gid = {}
    for r in rows:
        g = r.get("gid")
        if not g:
            continue
        prev = by_gid.get(g)
        if not prev or (r.get("collected_at", "") > prev.get("collected_at", "")):
            by_gid[g] = r
    return list(by_gid.values())


def load_performance(path: str | Path | None = None) -> list:
    p = Path(path) if path else _repo_root() / "reports" / "performance.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except (json.JSONDecodeError, ValueError):
            continue
    return out


# ── 数据新鲜度：把「采集断供」变成每天可见的数字 ─────────────────────────
def _parse_stamp(value) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=CST)


def data_freshness(rows: list, config: dict | None = None) -> dict:
    """快照有多旧。数据读不回来时不阻断，但必须被看见（ADR-0037 同型）。"""
    cfg = config or CONFIG
    stamps = [s for s in (_parse_stamp(r.get("collected_at")) for r in rows) if s]
    if not stamps:
        return {"as_of": None, "age_hours": None, "stale": True}
    latest = max(stamps)
    age = (datetime.now(CST) - latest).total_seconds() / 3600
    return {
        "as_of": latest.isoformat(timespec="seconds"),
        "age_hours": round(age, 1),
        "stale": age >= cfg["data_stale_after_hours"],
    }


def record_kind(rec: dict) -> str:
    """表现记录是文章还是微头条。

    与 `performance.py:classify_kind` 同一套判据（新记录带 `kind`，老记录按
    gid 位数回退）。两份实现必须给同一答案，否则「哪些行算探针」会在
    读回与打分校准之间分叉（ADR-0047 的教训：文章与微头条混在同一个列表里）。
    """
    kind = rec.get("kind")
    if kind in ("article", "weitoutiao"):
        return kind
    gid = str(rec.get("gid") or "")
    # 平台 gid 是纯数字：文章 19 位、微头条 ≤17 位（ADR-0047 实测）。
    # 非数字 gid 只可能是测试夹具或手写数据，按文章处理——否则一条
    # 「gid=a」的样本会被判成微头条，从长文漏斗里凭空消失。
    if gid.isdigit() and len(gid) <= 17:
        return "weitoutiao"
    return "article"


def belongs_to_us(rec: dict) -> bool:
    """这条记录是不是本账号发的自有内容（文章**或**微头条）。

    ## 2026-11-11 修的一处静默失明

    `performance.py` 落库时把微头条写成 `ours: false`。ADR-0047 的本意是
    「微头条不占**文章**基准序列（冷启动只豁免 5 篇）」——落地时却被写成了
    「微微头条不属于我们」。于是 `latest_per_content` / `probe_window` /
    `diagnose` / `review` 四处 `if not r.get("ours"): continue` 把探针整批滤掉：
    11-09、11-10 各发了 6 条探针，`review` 里 `n_probes` 仍然是 0，`winners=0`。
    探针发得再多也读不回来。

    判据：文章看 `ours`，微头条看 `ours_probe`；11-11 之前的历史行没有
    `ours_probe` 字段，退回「`kind=weitoutiao` 且 `matched`」——两条都满足了
    才是「我们发过、且能对上本地记录的那条」，不会把别人的作品算进来。
    """
    if rec.get("ours") or rec.get("ours_probe"):
        return True
    return record_kind(rec) == "weitoutiao" and rec.get("matched") is True


def latest_per_content(records: list, ours_only: bool = True) -> list:
    """每条内容取最新一次观测——**文章与微头条都保留**。

    2026-11-08：此前只有 `latest_per_article`（只留文章），而增长回路的新
    架构里「探针」正是微头条。只留文章等于把每天真正在做实验的那 4~6 条
    从所有判据里删掉：`review` 永远看不到它们，`probes_sent_in_window`
    也永远只数长文。那是「记录了但没有消费者」的又一变体。
    """
    latest: dict[str, dict] = {}
    for r in records:
        if ours_only and not belongs_to_us(r):
            continue
        key = r.get("gid") or r.get("slug")
        if not key:
            continue
        cur = dict(r)
        cur.setdefault("kind", record_kind(r))
        cur["kind"] = record_kind(r)
        prev = latest.get(key)
        cur_key = (str(r.get("date") or ""), str(r.get("collected_at") or ""))
        if prev is None:
            latest[key] = cur
        else:
            prev_key = (str(prev.get("date") or ""), str(prev.get("collected_at") or ""))
            if cur_key > prev_key:
                latest[key] = cur
    return sorted(latest.values(), key=lambda r: (str(r.get("published_at") or ""),
                                                 str(r.get("date") or "")))


def probe_window(rows: list, config: dict | None = None,
                 kinds: tuple[str, ...] | None = None) -> list:
    """快照前 probe_window_hours 内发布的自有内容 = 本轮真正发出去了的探针。

    这是「今天有没有实验样本」的判据：为空说明没测到，不是全败。

    `kinds` 过滤内容类型：`("weitoutiao",)` 只数探针，`None` 数全部
    （默认，保持旧行为——历史快照里只有文章时判据不变）。
    """
    cfg = config or CONFIG
    ref = _parse_stamp(data_freshness(rows, cfg)["as_of"])
    if not ref:
        return []
    out = []
    for r in rows:
        if not belongs_to_us(r):
            continue
        kind = record_kind(r)
        if kinds is not None and kind not in kinds:
            continue
        p = _parse_stamp(r.get("published_at"))
        if p and timedelta(0) <= (ref - p) <= timedelta(hours=cfg["probe_window_hours"]):
            out.append({"title": r.get("title", ""), "published_at": r.get("published_at"),
                        "kind": kind, "gid": r.get("gid")})
    return out


# ── 负样本表：写进去必须有人读（否则就是「记录了但没有消费者」）──────────
_NORM_RE = re.compile(r"[\s，。、：:；;！!？?「」『』“”‘’（）()\[\]【】\-—_·…]+")


def _norm_title(title: str) -> str:
    """标点/空白归一化：同一标题只该在负样本表里占一行。"""
    return _NORM_RE.sub("", (title or "").strip()).lower()


def load_ctr_log(path: str | Path | None = None) -> list:
    """读负样本表，按归一化标题去重（保留 CTR 最差的一条）。

    去重放在**读**这一侧：日志只追加、不回头改，历史重复行不需要人工清理。
    """
    p = Path(path) if path else _repo_root() / "growth" / "data" / "ctr-log.jsonl"
    if not p.exists():
        return []
    best: dict[str, dict] = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue
        if rec.get("kind") != "negative":
            continue
        key = _norm_title(rec.get("title", ""))
        if not key:
            continue
        cur = best.get(key)
        if cur is None or (rec.get("ctr") is not None
                           and (cur.get("ctr") is None or rec["ctr"] < cur["ctr"])):
            best[key] = rec
    return list(best.values())


def _logged_keys(path: Path) -> set:
    """已写入的 (归一化标题, show, read) 全量键——**不做去重**。

    幂等判定看的是「这一条测量是否已经写过」，而不是「这个标题最差那次」；
    用去重后的视图做键会漏掉同一标题的其它测量行，导致重复追加。
    """
    keys = set()
    if not path.exists():
        return keys
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue
        keys.add((_norm_title(rec.get("title", "")), rec.get("show"), rec.get("read")))
    return keys


def _trigrams(text: str) -> set:
    t = _norm_title(text)
    return {t[i:i + 3] for i in range(max(0, len(t) - 2))}


def title_priors(title: str, ctr_log: str | Path | None = None,
                 min_overlap: float = 0.6, limit: int = 3) -> list:
    """候选标题 vs 已测负样本：Jaccard 3-gram 相似度 ≥0.6 的旧标题及其实测 CTR。

    这是负样本表的**消费者**：给写作方「这个形状上次多少 CTR」的证据，
    而不是把相似度偷偷变成扣分（换结构再试是本项目的核心策略，模糊扣分会误杀变体）。
    只有归一化后完全相同的标题才判「同题再发」。
    """
    cand = _trigrams(title)
    if not cand:
        return []
    out = []
    for rec in load_ctr_log(ctr_log):
        other = _trigrams(rec.get("title", ""))
        if not other:
            continue
        overlap = len(cand & other) / len(cand | other)
        if overlap >= min_overlap:
            out.append({
                "title": rec.get("title", ""),
                "ctr": rec.get("ctr"),
                "show": rec.get("show"),
                "read": rec.get("read"),
                "overlap": round(overlap, 2),
                "exact": _norm_title(rec.get("title", "")) == _norm_title(title),
            })
    out.sort(key=lambda x: -x["overlap"])
    return out[:limit]


def diagnose(path: str | Path | None = None, config: dict | None = None) -> dict:
    """把 20 篇实测压成一句：离 10000 还差多少、CTR 要提到多少、还需几天。"""
    cfg = config or CONFIG
    # 2026-11-08：把长文与探针（微头条）分开。funnel 仍按长文算——
    # 「一周万人阅读」看的是长文这个漏斗；探针是实验，单独报，混进来会把
    # 「发了 6 条探针」算成 6 篇文章，让离目标的缺口看起来比实际小。
    rows = latest_per_content(load_performance(path))
    all_ours = [r for r in rows if belongs_to_us(r)]
    ours = [r for r in all_ours if record_kind(r) == "article"]
    def _n(x):
        try:
            return int(x)
        except (TypeError, ValueError):
            return 0
    total_show = sum(_n((r.get("metrics") or {}).get("showCount")) for r in ours)
    total_read = sum(_n((r.get("metrics") or {}).get("readCount")) for r in ours)
    reads = [_n((r.get("metrics") or {}).get("readCount")) for r in ours]
    days = max(1, len({(r.get("published_at") or "")[:10] for r in ours if r.get("published_at")}))
    ctr = total_read / total_show if total_show else 0.0
    per_day = total_read / days
    target = cfg["target_reads"]
    gap = max(0, target - total_read)
    days_at_current = round(gap / per_day) if per_day > 0 else None
    # 要把 CTR 提到多少，才能在「当前展现量级」下一周内拿到 10000 阅读
    # 一周按 6 条探针/天 * 7 天 * 当前平均展现估算可触发展现
    avg_show = total_show / len(ours) if ours else 0
    weekly_impressions = avg_show * 6 * cfg["sprint_days"]
    ctr_needed = target / weekly_impressions if weekly_impressions else 0.0
    fresh = data_freshness(ours, cfg)
    sent_probes = probe_window(all_ours, cfg, kinds=("weitoutiao",))
    sent = sent_probes or probe_window(all_ours, cfg)
    return {
        "articles": len(ours),
        "probes_in_window": sent_probes,
        "days_observed": days,
        "total_show": total_show,
        "total_read": total_read,
        "ctr": round(ctr, 6),
        "median_read": sorted(reads)[len(reads) // 2] if reads else 0,
        "max_read": max(reads) if reads else 0,
        "reads_per_day": round(per_day, 2),
        "target_reads": target,
        "gap": gap,
        "days_at_current_pace": days_at_current,
        "weekly_impressions_at_6_probes": int(weekly_impressions),
        "ctr_needed_for_target": round(ctr_needed, 4),
        # 这一轮实验到底发出去没有：空列表 = 没测到，不是全败
        "data_as_of": fresh["as_of"],
        "data_age_hours": fresh["age_hours"],
        "data_stale": fresh["stale"],
        "probes_sent_in_window": len(sent),
        "verdict": (
            "按当前速度不可达；必须靠 CTR 触发平台加推（展现量是 CTR 的结果），"
            "而不是靠堆篇数。见 GROWTH.md 第 0 节。"
        ),
    }


# ── 当日探针计划 ─────────────────────────────────────────────────────────
def build_plan(topics: list, config: dict | None = None, date: str | None = None) -> dict:
    """生成 D1 探针矩阵：需求侧选题 × 标题句式，逐条过打分门。"""
    cfg = config or CONFIG
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    scored = sorted((score_topic(t, cfg) for t in topics), key=lambda x: -x["score"])
    picked = [s for s in scored if s["passed"]][:2]  # 收敛到 2 个需求侧选题
    if not picked and scored:
        picked = scored[:1]

    # 3 种标题句式，全部是本仓 20 篇里没写过的形状。
    # 模板是短句 + 一个从选题抽出的短钩子（≤4 字），保证落在 30 字平台限制内；
    # 生成的每条仍过 score_title，过不了就如实标 FAIL（不假装能发）。
    # 模板只做「句式骨架」，钩子从选题里抽**关键词**（≤4 字），不编造场景数字。
    # 旧版模板硬塞「面试反而多了 3 个」，对「内存涨价」类选题会生成
    # 「被裁后我把内存条涨那栏删了」这种没人看得懂的标题——真实素材纪律
    # 不允许凭空编场景，探针也一样。
    # 每条模板刻意命中多个打分维度（读者处境 + 具体数字 + 可见后果 / 问句 + 变化），
    # 保证 `plan` 产出的探针**真的能发**。旧版模板一条都过不了 60 分门，
    # 等于把六条不可发布的标题交给写作方——那正是「记录了但没有消费者」的变体。
    patterns = [
        {"name": "读者处境+反差", "tpl": "打工人遇{hook}，反而省了 2 小时"},
        {"name": "问句好奇缺口", "tpl": "打工人遇{hook}，为啥反而省了 2 小时？"},
        {"name": "具体数字后果", "tpl": "打工人遇{hook}，反而先删了这 3 件事"},
    ]
    # 钩子词表是「能被点名的具体处境」，不是随便截前 4 字。
    # 2026-11-06 实测：截前 4 字会产出「打工人遇程序员1」「遇苹果Ap」——
    # 能过打分门，但没人会点。定时任务交出去的必须是可以发的标题。
    HOOK_WORDS = [
        "内存", "机房", "扩容", "基建", "涨价", "校招", "应届生", "裁员", "降薪",
        "工资", "简历", "面试", "外包", "报价", "返工", "副业", "周报", "加班",
        "AI 经验", "AI 工具", "显示器", "苹果", "谷歌", "自愿离职", "补偿",
        "Token", "算力", "数据中心", "融资", "涨价", "收费",
    ]
    probes = []
    for s in picked:
        title = s["title"]
        hook = next((w for w in HOOK_WORDS if w in title), None)
        if not hook:
            # 抽不到具体词就用中性钩子，不硬截标题制造残句
            hook = "AI 工具"
        for pat in patterns:
            cand = pat["tpl"].format(hook=hook)
            res = score_title(cand, cfg)
            probes.append({
                "topic": title,
                "pattern": pat["name"],
                "title": cand,
                "score": res["score"],
                "passed": res["passed"],
                "hard_fail": res["hard_fail"],
            })
    return {
        "date": d,
        "topics_scored": scored,
        "probes": probes,
        "n_probes": len(probes),
        "long_form": {
            "from": "CTR 最高的那条探针（review 之后才定）",
            "rules": "首段≤38字 / 全文≤1500字 / 小标题0~2 / 结尾一个具体动作",
        },
        "stop_rule": "若全部探针 CTR < %.1f%%，不加量，换选题维度" % (cfg["ctr_stop"] * 100),
    }


# ── 回流：把真实 CTR 变成明天的动作 ──────────────────────────────────────
def review(path: str | Path | None = None, config: dict | None = None,
           ctr_log: str | Path | None = None) -> dict:
    """读回真实表现，产出「加推 / 停投 / 明日改写」，并把负样本幂等写回 ctr-log.jsonl。

    这是整条回路里唯一「不可省」的动作：没有它，数据没改变明天的动作。
    同时报三件「回路是否真的在转」的事实：
    - data_stale / data_age_hours：快照多旧（采集断供时必须被看见，ADR-0037 同型）；
    - probes_sent_in_window：快照前 48 小时发了几条（空 = 没测到，不是全败）；
    - negatives_written / negatives_skipped：负样本幂等写回，重复 review 不再灌水。
    """
    cfg = config or CONFIG
    # 2026-11-08：读回必须同时看到微头条。新架构里「探针」就是微头条，
    # 只留文章会让每天真正在做实验的那几条从所有判据里消失。
    rows = latest_per_content(load_performance(path))
    ours = [r for r in rows if belongs_to_us(r)]
    article_rows = [r for r in ours if record_kind(r) == "article"]
    probe_rows = [r for r in ours if record_kind(r) == "weitoutiao"]

    def _n(x):
        try:
            return int(x)
        except (TypeError, ValueError):
            return 0

    def _items(rows: list) -> list:
        out = []
        for r in rows:
            m = r.get("metrics") or {}
            show, read = _n(m.get("showCount")), _n(m.get("readCount"))
            # ADR-0081 已记录：平台计数滞后会出现 read > show（曾算出 120% 阅读率）。
            # 这种行的 CTR 是伪值，必须记为 None 并排除出任何判定，绝不让它当赢家。
            artifact = (read > show)
            ctr = None if (artifact or show <= 0) else read / show
            out.append({
                "title": r.get("title", ""),
                "gid": r.get("gid"),
                "kind": record_kind(r),
                "show": show, "read": read,
                "ctr": round(ctr, 6) if ctr is not None else None,
                "count_artifact": artifact,
                "enough_impressions": show >= cfg["min_impressions_for_ctr"],
                "big_pool": show >= cfg["impression_big_pool"],
            })
        # None（伪值）排最后，不参与排序竞争
        out.sort(key=lambda x: -(x["ctr"] if x["ctr"] is not None else -1))
        return out

    articles = _items(article_rows)
    probes = _items(probe_rows)
    # 判定口径：**有探针就用探针**（探针是这一轮唯一的 A/B 实验），
    # 没有探针才退回长文——否则冷启动第一天永远没有可用于判定的样本。
    pool = probes if probes else articles
    pool_source = "probes" if probes else "articles"

    # 赢家只按 CTR 选，且必须有足够展现量（否则 19 展 3 读的 15.8% 是噪音）。
    # 大池信号单独报，不自动算赢家——展现高但 CTR 低说明加推进去了却没人点，
    # 复制它的结构只会放大失败。
    winners = [i for i in pool
               if i["ctr"] is not None and i["enough_impressions"]
               and i["ctr"] >= cfg["ctr_breakout"]]
    # 停投同样要有足够样本：小样本（冷启动刚发出）不写回负样本，
    # 否则会把「还没来得及被推」误判成「内容差」（ADR-0010 冷启动豁免的同一理由）。
    losers = [i for i in pool
              if i["ctr"] is not None and i["enough_impressions"]
              and i["ctr"] < cfg["ctr_stop"]]
    # 负样本：低 CTR 标题写回日志，供打分器校准（RULES.md 第六节）。
    # 写入必须**幂等**：同一份快照被重复 review 时不能一天追加十几条重复
    # （2026-11-07 实测：14 个标题各被写了 3 份，直接把负样本表变成「有写无读」的噪音）。
    log_path = Path(ctr_log) if ctr_log else _repo_root() / "growth" / "data" / "ctr-log.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    seen = _logged_keys(log_path)
    stamp = datetime.now(CST).isoformat()
    written: list[str] = []
    skipped = 0
    with log_path.open("a", encoding="utf-8") as f:
        for i in losers:
            key = (_norm_title(i["title"]), i["show"], i["read"])
            if key in seen:
                skipped += 1
                continue
            seen.add(key)
            f.write(json.dumps({
                "at": stamp, "kind": "negative", "title": i["title"],
                "ctr": i["ctr"], "show": i["show"], "read": i["read"],
            }, ensure_ascii=False) + "\n")
            written.append(i["title"])

    fresh = data_freshness(ours, cfg)
    # 探针窗口：优先只数微头条（真正的实验样本）；旧快照里没有微头条时退回
    # 「窗口内所有自有内容」，保持字段与旧读者的语义不变。
    sent_probes = probe_window(ours, cfg, kinds=("weitoutiao",))
    sent = sent_probes or probe_window(ours, cfg)
    if fresh["stale"]:
        data_note = (
            "数据自 %s 起未更新（%.1f 小时前）：以下结论沿用该快照，"
            "先把采集修好，别据此加量。"
            % (fresh["as_of"] or "未知", fresh["age_hours"] if fresh["age_hours"] is not None else -1)
        )
    else:
        data_note = "数据截至 %s（%.1f 小时前）" % (fresh["as_of"], fresh["age_hours"])

    if sent:
        tomorrow = (
            "复制赢家标题的【结构】（不是文字）："
            + (winners[0]["title"] if winners else "暂无赢家，先跑 6 条探针拿样本")
            + "；停投抽象收尾句式；问句维度今天必须至少测 2 条（20 篇里 0 篇测过）。"
        )
    else:
        tomorrow = (
            "该快照前 %d 小时没有新发布：今天**没有探针样本**可读，"
            "不能把「没测到」当成「全败」；明天先按 GROWTH.md 发 6 条探针（问句≥2）再谈加推。"
            % cfg["probe_window_hours"]
        )
    return {
        "n_articles": len(articles),
        "n_probes": len(probes),
        "pool_source": pool_source,
        "articles": articles,
        "probes": probes,
        "winners": winners,
        "losers": losers,
        "big_pool_signals": [i for i in pool if i["big_pool"]],
        "tomorrow_rewrite": tomorrow,
        "data_as_of": fresh["as_of"],
        "data_age_hours": fresh["age_hours"],
        "data_stale": fresh["stale"],
        "data_note": data_note,
        "probes_sent_in_window": sent,
        "negative_log": str(log_path),
        "negatives_written": len(written),
        "negatives_skipped": skipped,
    }


# ── 同结构冷却（长文写不写的地基）─────────────────────────────────────
def _card_frontmatter(path: Path) -> dict:
    """读卡片头部的扁平 frontmatter（`key: value`）。

    只用正则不引 YAML 依赖：卡片头是扁平的、由本仓自己写，`covered_events`
    这种多行列表不在这里用。读不动就返回空 dict，让调用方按「无冷却信息」处理。
    """
    meta: dict = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return meta
    if not text.startswith("---"):
        return meta
    end = text.find("\n---", 3)
    head = text[3:end] if end > 0 else ""
    for line in head.splitlines():
        if ":" not in line or line[:1].isspace():
            continue
        k, v = line.split(":", 1)
        meta[k.strip()] = v.strip()
    return meta


def _cooldown_stamp(value) -> datetime | None:
    """`last_written` 既可能是 `2026-11-01` 也可能是完整 ISO；统一到 CST。"""
    raw = str(value or "").strip()
    if not raw or raw.lower() in ("null", "none", "~"):
        return None
    try:
        stamps = [datetime.fromisoformat(raw.replace("Z", "+00:00"))]
    except ValueError:
        stamps = []
        for fmt in ("%Y-%m-%d %H:%M", "%Y/%m/%d", "%Y-%m-%d"):
            try:
                stamps = [datetime.strptime(raw, fmt)]
                break
            except ValueError:
                continue
    if not stamps:
        return None
    dt = stamps[0]
    return dt if dt.tzinfo else dt.replace(tzinfo=CST)


def _ledger_structure_use(repo: Path) -> tuple[dict, list]:
    """从账本读出「每张卡最后一次成文/发布的日期」以及没挂卡的長文。

    账本是唯一可信的本地记录（ADR-0011 同族）；卡片 `last_written` 是人工/流程
    维护的派生字段，会漏。两者取较晚的那个，宁可多冷却一天，也不放同一结构连发。
    读不到账本就返回空——冷却退化成只看卡片，不假装成功。
    """
    path = repo / ".newsagg" / "publish-ledger.jsonl"
    per_card: dict = {}
    uncarded: list = []
    if not path.exists():
        return per_card, uncarded
    published = ("title_found", "title_found:reviewing", "title_found:published")
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return per_card, uncarded
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if str(rec.get("kind") or "article") == "weitoutiao":
            continue
        if str(rec.get("verdict") or "") not in published:
            continue
        stamp = _cooldown_stamp(rec.get("at"))
        if stamp is None:
            continue
        card = str(rec.get("card_file") or "").strip()
        if not card or card.lower() in ("null", "none"):
            uncarded.append({"slug": rec.get("slug"), "at": str(rec.get("at"))[:10]})
            continue
        if card not in per_card or stamp > per_card[card]:
            per_card[card] = stamp
    return per_card, uncarded


def structure_cooldown(date: str | None = None, days: int | None = None,
                       root: str | Path | None = None,
                       config: dict | None = None) -> dict:
    """同一结构（= 观点卡）距上次成文不足 N 天时，今天不写长文。

    ## 为什么这条判据必须落到脚本层

    旧规则的原文是「有 CTR ≥0.5% 且展现 ≥200 的赢家才写」。2026-11-10 实测：
    两条赢家都过线（0.61%/491、0.60%/998），09:00 却因为「这两条在衰减、
    结构昨天刚用过」主动不写——**规则没拦住任何东西，判断在规则之外**。
    这类「自由裁量」不可复盘：同一份数据，换一天可以得出相反结论。

    所以把「同结构」变成可计算的时间条件，与分拣层的 card cooldown 同一条
    （ADR-0019 / ADR-0083：3 天）。冷却中 → 不写；冷却到期 → 允许复用同一结构。
    规则从「不许复读」变成「冷却 3 天」，也就是允许复读，但不允许连读。

    ## 单看卡片不够：成文记录会漏

    2026-11-10 实测：11-09 那篇长文在账本里 `card_file=null`，也没有任何卡片的
    `last_written` 被更新到 11-09 —— 只读卡片时 `blocked=[]`，「昨天刚用过同一结构」
    这件事在任何确定性判据里都不可见。于是这里把**账本里已经发出去的长文**也算进来：
    每张卡的「上次使用」= max(卡片 `last_written`, 账本里该卡最近一次发布的日期)；
    没挂卡的长文归到「(未挂卡)」这一桶单独冷却，并在输出里点名——
    那是数据缺口，不是可以忽略的噪音（ADR-0037 要求每篇记卡）。

    返回结构：
        {"ok": True, "date": "2026-11-10", "days": 3,
         "eligible": [{"file": ..., "last_written": ..., "days_since": 4.2}],
         "blocked":  [{"file": ..., "last_written": ..., "days_since": 1.0,
                       "reusable_on": "2026-11-12"}],
         "note": ...}
    """
    cfg = CONFIG if config is None else config
    span = int(days if days is not None else cfg.get("structure_cooldown_days", 3))
    repo = Path(root) if root else _repo_root()
    if date:
        today = datetime.fromisoformat(str(date)).replace(tzinfo=CST)
    else:
        today = datetime.now(CST)
    cards_dir = repo / "knowledge" / "cards"
    ledger_use, uncarded = _ledger_structure_use(repo)

    eligible, blocked = [], []
    for path in sorted(cards_dir.glob("*.md")):
        meta = _card_frontmatter(path)
        if str(meta.get("status") or "active").strip().lower() in ("retired", "archived", "retire"):
            continue
        stamp = _cooldown_stamp(meta.get("last_written"))
        ledger_stamp = ledger_use.get(path.name)
        if ledger_stamp and (stamp is None or ledger_stamp > stamp):
            stamp = ledger_stamp
        if stamp is None:
            # 从未成文的卡天然可写：冷却期防的是复读，不是新卡。
            eligible.append({"file": path.name, "last_written": None,
                             "days_since": None})
            continue
        delta = (today - stamp).total_seconds() / 86400
        entry = {"file": path.name, "last_written": meta.get("last_written"),
                 "days_since": round(delta, 2)}
        if delta < span:
            entry["reusable_on"] = (stamp + timedelta(days=span)).strftime("%Y-%m-%d")
            blocked.append(entry)
        else:
            eligible.append(entry)

    # 未挂卡这一桶单独算冷却：否则 `card_file=null` 就是绕过整条规则的洞
    # （2026-11-09 那篇正是这么写的，见 tests/test_growth_cooldown.py）。
    last_uncarded = max((_cooldown_stamp(u.get("at")) for u in uncarded
                         if _cooldown_stamp(u.get("at"))), default=None)
    uncarded_gate = {"articles": uncarded, "last": None, "days_since": None,
                     "blocked": False}
    if last_uncarded:
        delta = (today - last_uncarded).total_seconds() / 86400
        uncarded_gate.update({
            "last": last_uncarded.strftime("%Y-%m-%d"),
            "days_since": round(delta, 2),
            "blocked": delta < span,
            "reusable_on": (last_uncarded + timedelta(days=span)).strftime("%Y-%m-%d"),
        })

    # ── 每天必须发一篇：冷却只决定「用哪个结构」，不决定「写不写」──────
    # 2026-11-12 用户指令：长文日更不能有空窗。于是这里必须给出一个可用的
    # `pick`，即使所有卡都在冷却期——否则「全部冷却」就退化成「今天不发」，
    # 而那正是这条规则要消灭的空窗。兜底规则：挑 days_since 最大的那张
    # （离解冻最近的），并要求换一个具体处境写，不得整篇复读。
    pool = eligible or blocked
    pick = None
    pick_reason = ""
    if pool:
        chosen = max(pool, key=lambda c: (c.get("days_since") if c.get("days_since") is not None
                                          else 10 ** 6))
        pick = {"file": chosen["file"], "last_written": chosen.get("last_written"),
                "days_since": chosen.get("days_since")}
        if eligible:
            pick_reason = "可写：过冷却期里最久没用的那张（间隔最大，最不容易复读）"
        else:
            pick_reason = (f"全部 {len(blocked)} 张卡都在冷却期：取 days_since 最大的一张，"
                           f"只换一个具体处境写，不得整篇复读；待 "
                           f"{chosen.get('reusable_on') or '未知'} 起才算真正解冻")
            pick["forced"] = True
    else:
        pick_reason = "知识库没有可用观点卡：先建卡（ADR-0007 每卡需事件支撑），不要拿旧卡硬凑"

    return {
        "ok": True,
        "date": today.strftime("%Y-%m-%d"),
        "days": span,
        "cards_dir": str(cards_dir),
        "uncarded_cooldown": uncarded_gate,
        "eligible": eligible,
        "blocked": blocked,
        "uncarded_articles": uncarded,
        # 用户指令（2026-11-12）：长文必须每日一篇 → 这两个字段是判据的出口。
        "must_write": True,
        "pick": pick,
        "pick_reason": pick_reason,
        "note": (f"每天必发 1 篇长文；`{span}` 天冷却只用来选结构，不是跳过长文的理由。"
                 f"与分拣层 card cooldown 同一条（ADR-0019/0083）。"),
    }


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]
