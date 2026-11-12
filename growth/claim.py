# -*- coding: utf-8 -*-
"""选题判据（ADR-0097）：内涵 + 外壳，两条判据各管一件事。

- 内涵 = 反方句式：能说出「主流说 X；我不同意，因为 Y」。命名不出反方，就是在复述。
  只对**长文**必填；微头条探针 80~200 字装不下，硬塞会写成博论。
- 外壳 = 主语测试：标题主语必须是一个具体的人。它**不另造词表**——用的就是
  score_title 里「具体主体 +20」「读者处境 +25」那两个权重所依据的
  READER_MARKERS / SUBJECT_MARKERS，只是从加分改成门。

纪律（同 growth/engine.py）：
- 纯标准库。
- 只判形式，不判观点好坏——「这个判断对不对」不是代码能回答的。
- 机检故意做**弱**：命中标记即过。强检留给人工验收那一段（简报「今日判断复盘」）。
  一条判据如果穷到只能靠人工，就不要假装代码在管它。
"""
from __future__ import annotations

import re
from pathlib import Path

from .engine import (CONFIG, INDUSTRY_MARKERS, READER_MARKERS,
                     SUBJECT_MARKERS)

# plan 文件里承载内涵的段标题（09:00 任务必须写这一段）
PLAN_SECTION = "判断（反方句式）"

# 「一个具体的人」= 读者处境（你/我/打工人/被裁/接单…）+ 可点名的岗位
PERSON_WORDS = list(READER_MARKERS) + list(SUBJECT_MARKERS)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _has_any(text: str, words) -> tuple[bool, str]:
    for w in words:
        if w in text:
            return True, w
    return False, ""


def check_subject(title: str, config: dict | None = None) -> dict:
    """主语测试：标题里必须有一个具体的人。

    通过 = 命中 PERSON_WORDS 任一（可用 CONFIG['subject_person_words'] 覆盖）。
    警告（不拦）= 标题开头 6 字内有行业/趋势词——即使后面带人，也容易读成行业主语。
    """
    cfg = (config or CONFIG)
    t = _norm(title)
    hard_fail: list[str] = []
    warnings: list[str] = []
    hits: list[str] = []

    if not t:
        hard_fail.append("标题为空")
        return {"ok": False, "title": t, "hard_fail": hard_fail,
                "warnings": warnings, "person_hits": hits}

    for w in cfg.get("subject_person_words") or PERSON_WORDS:
        if w in t:
            hits.append(w)

    if not hits:
        hard_fail.append(
            "主语测试：标题主语必须是一个具体的人（岗位/身份/人称），"
            "不能是行业、趋势、公司或技术")

    head = t[:6]
    for w in INDUSTRY_MARKERS:
        if w in head:
            warnings.append(
                f"以「{w}」开头：即使含人，主语仍可能被读成行业/技术")
            break

    return {
        "ok": not hard_fail,
        "title": t,
        "hard_fail": hard_fail,
        "warnings": warnings,
        "person_hits": hits,
    }


def check_claim(text: str, config: dict | None = None) -> dict:
    """内涵：反方句式。三段都得在——有反方、有分歧、有理由。

    缺任何一段，就退回「复述事实 + 一句评论」。
    """
    cfg = (config or CONFIG)
    t = _norm(text)
    hard_fail: list[str] = []
    warnings: list[str] = []

    lo = cfg.get("claim_min_chars", 20)
    hi = cfg.get("claim_max_chars", 300)
    if len(t) < lo:
        hard_fail.append(f"太短（{len(t)} 字 < {lo}）：一句话塞不下反方 + 理由")
    if len(t) > hi:
        warnings.append(f"偏长（{len(t)} 字 > {hi}）：内涵是一段判断，不是一段正文")

    has_opp, opp = _has_any(t, cfg.get("claim_opponent_markers", []))
    has_dis, dis = _has_any(t, cfg.get("claim_dissent_markers", []))
    has_rea, rea = _has_any(t, cfg.get("claim_reason_markers", []))

    if not has_opp:
        hard_fail.append("说不出反方：找不到「主流/很多人/共识…」，说明没有要反驳的对象")
    if not has_dis:
        hard_fail.append("没有分歧：找不到「不同意/但/然而/其实…」，说明只是在顺着说")
    if not has_rea:
        hard_fail.append("没有理由：找不到「因为/原因/在于…」，说明判断没有支撑")

    return {
        "ok": not hard_fail,
        "text": t,
        "hard_fail": hard_fail,
        "warnings": warnings,
        "shape": {"opponent": opp, "dissent": dis, "reason": rea},
    }


def check_plan(path, config: dict | None = None) -> dict:
    """校验 09:00 的 plan 文件里那段内涵。

    段标题固定为 `## 判断（反方句式）`（任意层级 + 该标题都认），
    正文取到下一个同级或更高级标题为止。
    """
    p = Path(path)
    if not p.exists():
        return {"ok": False, "path": str(p), "section_found": False,
                "hard_fail": [f"plan 不存在：{p}"], "warnings": []}

    text = p.read_text(encoding="utf-8", errors="replace")
    m = re.search(
        r"^(#{1,6})[ \t]*" + re.escape(PLAN_SECTION) + r"[ \t]*$",
        text, re.MULTILINE)
    if not m:
        return {
            "ok": False, "path": str(p), "section_found": False,
            "hard_fail": [f"plan 里没有「{PLAN_SECTION}」段："
                          "09:00 必须先写下判断再动笔（缺它就是把写作交给复述）"],
            "warnings": [],
        }

    level = len(m.group(1))
    rest = text[m.end():].lstrip("\r\n")
    stop = re.compile(r"^#{1,%d}[ \t]" % level, re.MULTILINE)
    sm = stop.search(rest)
    body = (rest[:sm.start()] if sm else rest).strip()

    r = check_claim(body, config)
    r.update({"path": str(p), "section_found": True,
              "claim_chars": len(_norm(body))})
    return r


def check_all(title: str, claim_text: str | None = None,
              config: dict | None = None) -> dict:
    """长文一次过两道门：外壳 + 内涵。探针只跑 check_subject。"""
    cfg = (config or CONFIG)
    subject = check_subject(title, cfg)
    out = {"ok": subject["ok"], "subject": subject, "claim": None}
    if claim_text is None:
        return out
    claim = check_claim(claim_text, cfg)
    out["claim"] = claim
    out["ok"] = subject["ok"] and claim["ok"]
    return out
