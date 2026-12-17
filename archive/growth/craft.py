# -*- coding: utf-8 -*-
"""叙事观测镜（2026-11-06 第二轮重构）。

**它只观察，不判定。** 没有分数、没有 passed、没有拒发，也绝不进 CI 红灯。
理由见 `CRAFT.md` 第 2、4 节：文笔不能机械判定；一个把错规则做成硬门的系统，
会在你还没发现它错时把所有稿子全拦下来（ADR-0069 的教训，不能换方向重犯）。

它量的是作家真正在意的六件事：
  1. 有没有一帧能看见的画面（单位：可见的瞬间，不是观点）
  2. 有没有感官（声/光/温度/重量/安静）
  3. 叙述者在不在现场（在场 ≠ 编造经历，见 CRAFT.md 1.2）
  4. 节奏是不是同一种呼吸（段落长度离散度 + 单句段）
  5. 规整过渡词密度（AI 味最稳定的指纹）
  6. 收尾留下的是什么（动作 / 画面 / 问句 / 自我限定）

唯一消费者：`python -m growth craft <file>`、`craft-compare`、`craft-demo`，
以及 `tests/test_growth_craft.py`。纯标准库，Python 3.9+。
"""
from __future__ import annotations

import io
import re
import statistics
from pathlib import Path

# ── 词表：宁可漏检，不可误标（沿用 ADR-0082 的纪律）────────────────────
# 收的都是**具体可见**的词；「机制/层面/维度」这类抽象词一个都不收，
# 否则「有抽象名词」会被误读成「有画面」。
SCENE_MARKERS = [
    "坐在", "走进", "打开", "放下", "接到", "递给", "盯着", "翻到", "合上",
    "屏幕", "键盘", "工位", "会议室", "桌上", "手里", "窗口", "价签",
    "凭证", "报表", "购物车", "任务管理器", "那沓", "一行字", "一封信",
    "灯", "咖啡", "门口", "走廊", "电梯", "抽屉", "文件夹", "截图",
]
SENSE_MARKERS = [
    "看见", "听见", "闻到", "摸到", "亮", "响", "冷", "烫", "沉",
    "轻", "安静", "吵", "刺眼", "发烫", "空白", "一愣", "停了一下",
]
# 在场的叙述者：有身体、有时间点、有动作。刻意不含单字「我」。
PRESENT_MARKERS = [
    "我坐", "我打", "我接", "我翻", "我看", "我听", "我记", "我问", "我等",
    "我删", "我买", "我试", "我走", "我拿", "我盯", "我放下", "我合上", "我愣",
    "你打开", "你放下", "你盯着", "你手里", "你面前", "你走", "你接", "你翻",
    "那天", "那天下午", "当晚", "今早", "昨晚", "上周", "三年前", "上个月",
]
# 批注员：站在稿子外面说明自己的判断口径。
# **这不是缺点**——它是这批量产稿最诚实的地方。量它只为做对照：
# 一篇里若只有批注员、没有一个在场的人，读者就见不到人。
#
# 纪律（ADR-0082）：宁可漏检，不可误标。只收**明确指向作者自己动作**的短语；
# 像「口径」「判据」「前提」这类词在改写稿里常常只是口语带过的一句严谨说明，
# 收进来会把「诚实」误标成「批注员」，进而把改写方向带歪（第一版就犯了这个错：
# 原稿 5、改写 11，看着像变差，其实只是词表太宽）。
ANNOTATOR_MARKERS = [
    "我推的", "我算的", "我按", "我没找到", "我没核实", "我不采信", "我随手",
    "我的判断", "上面这段是我", "这是我推", "口径要说清", "按转述计", "不写数字",
]
# ── 在场帧（embodied frame）────────────────────────────────────────────
# 作家的「在场」不等于第一人称。CRAFT.md 1.2 给了三条不撒谎的路径：
# 写读者的在场、写报道里真实的人、写物的在场。它们的共同形状是
# 「一个具体的人 + 一个具体动作 + 一个具体物件」，而不是「我」字。
# 第一版词表只收「我坐/你打开」，结果把改写稿里「一沓凭证递到新人手里」
# 这种最典型的在场帧漏成 0——**镜子照不见它声称要照的东西**，这是效度缺陷。
# 所以改成按句检测共现：一句里同时出现 [人物] + [动作] + [物件] 即记一帧。
FRAME_PERSON = ["新人", "实习生", "应届生", "助理", "他", "她", "财务", "师傅",
                "同事", "老板", "面试官", "有人", "你", "我", "管理者", "员工",
                "那个人", "谁"]
FRAME_ACTION = ["递到", "递给", "接过", "核对", "翻到", "翻", "放下", "退回",
                "重做", "打开", "合上", "盯着", "站在", "拿着", "问", "指出",
                "记下", "列一行", "算", "排", "等", "抬", "删"]
FRAME_OBJECT = ["凭证", "报表", "屏幕", "键盘", "桌上", "手里", "那沓", "购物车",
                "任务管理器", "价签", "一行字", "文件夹", "截图", "窗口", "抽屉",
                "方案", "资料", "数字", "结果", "名额", "简历", "结果"]
# 规整过渡词：AI 味最稳定的指纹（xhs-humanizer 清单的通用部分）
TRANSITIONS = [
    "然而", "值得注意的是", "除此之外", "值得一提的是", "总而言之",
    "总的来说", "首先", "其次", "不仅", "各种", "各类", "换句话说",
]
ACTION_END = ["先别", "记下来", "列一行", "问一次", "满五条", "做一件事",
              "今天做", "今晚做", "从今天起", "把", "算一遍", "查一下"]
BOUNDARY_END = ["什么情况下我会改口", "改口", "边界声明", "我不确定", "前提", "不采信"]
IMAGE_END = ["三年后", "明年", "那时候", "某天", "有一天", "到时候", "那一秒", "那一刻"]

# 内部流水线词汇：出现即说明稿子把编辑部的工作台端给了读者。
# 取词的判据是「读者不可能知道它指什么」，不是「我们的术语表里有没有」。
INTERNAL_TERMS = [
    "候选池", "探针", "打分", "分拣", "挂卡", "观点卡", "复读",
    "冷却期", "长文漏斗", "CTR", "冷启动", "prior_evidence",
]


def _body_only(text: str) -> str:
    """只取正文：去掉 H1 之后的「改写说明 / 对照表 / 元信息」部分。

    第一版把文末的改写说明表格也读进去了，于是表格里的示例句被当成正文的
    在场帧（`| 第 1 帧 | …`）。观测镜必须只照正文，否则它在量自己的说明书。
    """
    title_m = re.search(r"^#\s+(.+)$", text, re.M)
    body = text[title_m.end():] if title_m else text
    # 2026-12-02：「元信息」这一项 regex 里早就写着，但 `## 元信息` 前面没有中文，
    # `.*` 匹配不到，于是元信息块被当正文量进去（押 12-02 那篇量出 chars=1836、
    # internal_leak_words 命中正文里根本不存在的「候选池/挂卡」）。改成显式二级标题匹配。
    cut = re.search(r"^[ \t]*##[ \t]+(?:元信息|改写说明|对照|说明|附录|注释)", body, re.M)
    if cut:
        body = body[:cut.start()]
    # 引用块（>）是元说明，不是正文
    body = re.sub(r"^>.*$", "", body, flags=re.M)
    return body


def _paragraphs(body: str) -> list[str]:
    """去掉标题、引用块、说明块后的正文段落。"""
    parts = re.split(r"\n\s*\n", body)
    out = []
    for p in parts:
        p = p.strip()
        if not p or p.startswith("#") or p.startswith(">"):
            continue
        if p.startswith("**说明") or p.startswith("说明："):
            continue
        if p.startswith("|") or p.startswith("---"):  # 表格 / 分隔线
            continue
        out.append(p)
    return out


def _count(text: str, words: list[str]) -> tuple[int, list[str]]:
    hits = [(w, text.count(w)) for w in words if w in text]
    return sum(c for _, c in hits), [w for w, _ in hits]


def _embodied_frames(plain: str) -> list[str]:
    """数「人在场」的帧：一句里同时有 [人] + [动作] + [物件]，且**句子在写动作**。

    按句而不是按词，避免「他 / 算 / 数字」散在三处被拼成一帧。
    另外要排除论证句：原稿里「他设想了一个部门：原本要招几个助理整理资料、
    核对报表」虽然人/动作/物件齐全，但它是在讲一个设想，不是一帧能看见的画面。
    判据用「论证标记」+ 句长：带冒号展开、含「应该/意味着/说明/能确定/判据」
    或超过 45 字的句子，一律不算在场帧。宁可漏检，不可误标（ADR-0082）。
    """
    ARGUMENT = ["设想", "应该", "意味着", "说明", "能确定", "判据", "不管",
                "不是", "而是", "如果", "因为", "所以", "：", "；", "口径",
                "结构", "机制", "层面", "份额", "降幅", "占比"]
    sentences = re.split(r"[。！？\n]", plain)
    frames = []
    for s in sentences:
        s = s.strip()
        if not s or len(s) > 32:
            continue
        if any(w in s for w in ARGUMENT):
            continue
        if (any(w in s for w in FRAME_PERSON)
                and any(w in s for w in FRAME_ACTION)
                and any(w in s for w in FRAME_OBJECT)):
            frames.append(s[:60])
    return frames


def observe(text: str) -> dict:
    """观测一篇稿子的叙事特征。返回的全是**观察值**，不含任何判定字段。

    刻意没有 `score` / `passed` / `ok`：一旦有，它就会被接成第 95 条硬门。
    """
    title_m = re.search(r"^#\s+(.+)$", text, re.M)
    body = _body_only(text)
    paras = _paragraphs(body)
    plain = "\n".join(paras)
    chars = len(plain.replace("\n", "").replace(" ", ""))
    per_k = 1000.0 / max(1, chars)  # 每千字密度

    scene_n, scene_w = _count(plain, SCENE_MARKERS)
    sense_n, sense_w = _count(plain, SENSE_MARKERS)
    present_n, present_w = _count(plain, PRESENT_MARKERS)
    annot_n, annot_w = _count(plain, ANNOTATOR_MARKERS)
    trans_n, trans_w = _count(plain, TRANSITIONS)
    frames = _embodied_frames(plain)

    lens = [len(p.replace("\n", "")) for p in paras]
    # 单句段：只有一句（一个句末标点且它就在末尾，或纯短句）
    one_sentence = 0
    for p in paras:
        s = p.replace("\n", "").strip()
        if len(s) <= 40 and sum(s.count(c) for c in "。！？!?") <= 1:
            one_sentence += 1

    tail = paras[-1] if paras else ""
    ending = []
    if any(w in tail for w in ACTION_END):
        ending.append("动作/待办")
    if any(w in tail for w in IMAGE_END):
        ending.append("未到的时刻/画面")
    if "？" in tail or "?" in tail:
        ending.append("问句")
    if any(w in tail for w in BOUNDARY_END):
        ending.append("自我限定")
    if not ending:
        ending.append("陈述/结论")

    # 内部流水线词汇：读者的稿子里不该出现编辑部的术语。
    # 2026-11-12 那篇开口就是「今天候选池里有三条」，把工作台搬到了读者面前。
    leak_words = [w for w in INTERNAL_TERMS if w in plain]

    # 提醒是**问题**，不是判定。用「是不是又…」而不是「不合格」。
    reminders = []
    if scene_n == 0:
        reminders.append("通篇没有一帧能看见的画面：读者放下手机后剩下的是哪个瞬间？")
    elif scene_n * per_k < 2:
        reminders.append("画面很稀：能不能把某一句判断换成一个人在做的动作？")
    if sense_n == 0:
        reminders.append("没有声音/温度/重量/光：这一篇是只有脑子、没有身体吗？")
    if not frames:
        reminders.append("通篇没有一帧「人 + 动作 + 物件」：读者见不到一个人，只见判断。")
    elif present_n == 0:
        reminders.append("有在场帧，但没有第一/第二人称的近身视角：读者是被带着看，还是站在对面看？")
    if leak_words:
        reminders.append(
            "正文里出现了内部词汇（" + "、".join(leak_words) + "）："
            "这是编辑部的说法，读者不知道它们指什么，换成他的说法。")
    if lens and statistics.pstdev(lens) / max(1, statistics.mean(lens)) < 0.30:
        reminders.append("段落长度太匀：该短的地方只有一句、该长的地方敢撑满吗？")
    if one_sentence == 0:
        reminders.append("没有一处单句成段的停顿：最重的那句话有没有被单独放一行？")
    if ending == ["动作/待办"]:
        reminders.append("收尾派了一件活：能不能留一个没说尽的画面，让人想回一句？")

    return {
        "title": title_m.group(1).strip() if title_m else "",
        "chars": chars,
        "paragraphs": len(paras),
        "scene_hits": scene_n,
        "scene_per_1k": round(scene_n * per_k, 2),
        "scene_words": scene_w,
        "sense_hits": sense_n,
        "sense_per_1k": round(sense_n * per_k, 2),
        "sense_words": sense_w,
        "present_self_hits": present_n,
        "present_words": present_w,
        "annotator_self_hits": annot_n,
        # 「在场帧」才是作家那一层的有效指标：一个具体的人 + 动作 + 物件。
        # 它覆盖「写报道里真实的人 / 写读者 / 写物」三条不撒谎的路径，
        # 而不是只看有没有「我」字（那会把最典型的在场帧漏成 0）。
        "embodied_frames": len(frames),
        "embodied_frame_samples": frames[:5],
        "in_presence_ratio": (
            round(present_n / max(1, annot_n), 2) if annot_n else None
        ),
        "paragraph_char_cv": (
            round(statistics.pstdev(lens) / max(1, statistics.mean(lens)), 3)
            if lens else 0
        ),
        "one_sentence_paragraphs": one_sentence,
        "short_paragraphs": sum(1 for l in lens if l < 40),
        "longest_paragraph": max(lens) if lens else 0,
        "transition_hits": trans_n,
        "transition_words": trans_w,
        "ending_shape": ending,
        "internal_leak_words": leak_words,
        "reminders": reminders,
    }


def compare(before: str, after: str) -> dict:
    """前后对照。只报差值，不下「哪个更好」的结论——那要读者说了算。"""
    a, b = observe(before), observe(after)
    keys = ["chars", "paragraphs", "scene_hits", "scene_per_1k",
            "sense_hits", "sense_per_1k", "present_self_hits",
            "embodied_frames", "annotator_self_hits", "paragraph_char_cv",
            "one_sentence_paragraphs", "short_paragraphs",
            "longest_paragraph", "transition_hits"]
    delta = {k: round(b[k] - a[k], 3) for k in keys}
    return {
        "before": a,
        "after": b,
        "delta": delta,
        "ending_before": a["ending_shape"],
        "ending_after": b["ending_shape"],
        "note": "差值是观察，不是评分；这些数字不能证明「改写更好」，只能证明「写法不同」。",
    }


def load(path: str | Path) -> str:
    with io.open(str(path), "r", encoding="utf-8") as f:
        return f.read()
