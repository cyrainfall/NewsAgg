#!/usr/bin/env python3
"""写作任务书生成：把分拣决策 + 可选背景 拼成 wewrite 可用的 brief。

2026-11-06 重构（GROWTH.md）：
- 旧版强制「引用或推进观点卡」（ADR-0026）+ 23 条散文写作规则 + 发布前
  独立 Elon 评审 + 四个只打标签的正文观察项。这套东西服务「系统变稳/变聪明」，
  但 20 篇实测累计 63 阅读、CTR 0.19%——规范越厚，产出越不像会被点开的东西。
- 现在只产出**增长 brief**：唯一 KPI 是 CTR，规则唯一副本 `growth/RULES.md`，
  机读实现 `growth/engine.py`，发布门 `title_rules.check_title(growth_engine=True)`。
- 观点卡降级为可选背景（推荐流读者没读过上一篇，续写 = 重复 + 看不懂）。
- 发布后唯一必做动作是 `python -m growth review`（数据必须改变明天的动作）。

本脚本只做拼接（确定性工作），写作与判断由 wewrite / 编排 agent 完成。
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


def _load_cardfm():
    """加载同目录的 `cardfm`（观点卡 frontmatter 的唯一解析实现，ADR-0042）。

    用 sys.path 注入而不是直接 `import cardfm`：本脚本既可能被 `python3 <路径>`
    直接执行（脚本目录自动在 sys.path 上），也可能被 importlib 按路径加载
    （那时脚本目录不在 sys.path 上）。两种方式都要能工作。
    """
    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    import cardfm
    return cardfm


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """委托给同目录 `cardfm`（ADR-0042：三份拷贝漂移过一次，只留一份实现）。"""
    fm, body, _ = _load_cardfm().parse_frontmatter(text)
    return fm, body


def _load_growth_engine():
    """加载仓库根的 `growth/engine.py`（增长规则的唯一实现）。

    与上面两个 loader 同一套做法：按路径加载，不复制 CONFIG——
    ADR-0042 的教训：契约的两份实现会静默漂移。
    """
    import importlib.util
    path = repo_root() / "growth" / "engine.py"
    spec = importlib.util.spec_from_file_location("growth_engine_shared", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_card(path: Path) -> dict:
    fm, body = parse_frontmatter(path.read_text(encoding="utf-8"))
    return {
        "file": path.name,
        "issue": fm.get("issue") or path.stem,
        "covered_events": fm.get("covered_events") or [],
        "last_written": fm.get("last_written"),
        "body": body.strip(),
    }


def extract_section(body: str, name: str) -> str:
    """从卡片正文中抽取一节（## 名称 ... 到下一个 ## 或文末）。"""
    m = re.search(rf"^##\s+{re.escape(name)}\s*$", body, re.M)
    if not m:
        return ""
    rest = body[m.end():]
    nxt = re.search(r"^##\s+", rest, re.M)
    return (rest[:nxt.start()] if nxt else rest).strip()


def build_brief(decision: dict, card: dict | None, style: dict, target_words: str) -> str:
    """拼装 brief。素材锚点只放**输入里真实存在**的内容，不编造。"""
    ev = decision.get("event") or {}
    members = ev.get("members") or []
    evidence = ev.get("key_evidence") or []

    lines: list[str] = []
    lines.append("# 写作任务书（由 NewsAgg 自动生成）")
    lines.append("")
    lines.append(f"生成时间：{datetime.now(CST).isoformat()}")
    lines.append("")

    # ── 选题 ──
    lines.append("## 选题")
    if card:
        lines.append(f"**议题**：{card['issue']}")
        lines.append("")
        lines.append(f"**本次事件**：{ev.get('summary', '（未提供）')}")
        lines.append("")
        if decision.get("whats_new"):
            lines.append(f"**推进方向**：{decision['whats_new']}")
            lines.append("")
    else:
        lines.append(f"**议题**：{decision.get('new_issue', '（未提供）')}")
        lines.append("")
        lines.append(f"**本次事件**：{ev.get('summary', '（未提供）')}")
        lines.append("")

    # ── 背景参考（可选，2026-11-06 重构：不再强制续写）──
    # 旧版这里是「必须引用或推进，不得另起」（ADR-0026）。它服务于认知资产的
    # 累积，但推荐流读者没有读过上一篇——「续写」在他眼里是重复 + 看不懂。
    # 20 篇实测 CTR 0.19% 之后，卡降级为**可选背景**；文章必须对第一次
    # 见到该话题的读者自足，不得要求任何前置上下文。
    if card:
        lines.append("## 背景参考（可选，不是续写义务）")
        lines.append("以下是系统已有的认知，**只供你判断事实**：文章必须对没读过上一篇的读者自足，")
        lines.append("不要复述卡的历史演化、不要写「我上次说过」、不要以推进旧判断为结构。")
        lines.append("")
        cur = extract_section(card["body"], "当前判断")
        if cur:
            lines.append("**已有判断（仅供核对事实）**：")
            lines.append(cur)
            lines.append("")
        facts = extract_section(card["body"], "依据事实")
        if facts:
            lines.append("**可用事实**：")
            lines.append(facts)
            lines.append("")

    # ── 钱落点（ADR-0058）──
    # 分拣每天都在决策里写这一段（2026-10-21 起，300+ 字，具体到角色），
    # 但它此前**没有任何消费者**：写作阶段拿不到，简报也不印。等于模型每天
    # 认真做了一次「这事跟谁的什么处境有关」的判断，然后扔掉了。
    # 这一段是「分拣的判断」到「写作的落点」之间唯一的桥，必须显式传过去，
    # 而不是让写作阶段自己从素材里重新猜一遍（那会得到另一套角色划分）。
    money_point = (decision.get("money_point") or "").strip()
    if money_point:
        # 2026-11-06 重构：从「必须落到这些角色上」降级为参考。
        # 它是分拣的供给侧判断；若与「读者会点开什么」冲突，以后者为准。
        lines.append("## 钱落点（分拣参考，不是强制落点）")
        lines.append("**若它与「谁会在信息流里点开」冲突，以读者为准，直接换角度。**")
        lines.append("")
        lines.append(money_point)
        lines.append("")

    # ── 真实素材锚点（只放输入里真实存在的）──
    lines.append("## 真实素材锚点")
    lines.append("**只使用以下素材。不得补写未提供的数字、引述、案例或个人经历。**")
    lines.append("")
    if evidence:
        for e in evidence:
            lines.append(f"- {e}")
        lines.append("")
    if members:
        lines.append("**报道来源**：")
        for mm in members:
            lines.append(f"- {mm}")
        lines.append("")

    # ── 人格与字数 ──
    lines.append("## 写作要求")
    lines.append(f"- **账号**：{style.get('name', '')}（{style.get('industry', '')}）")
    lines.append(f"- **目标读者**：{style.get('target_audience', '')}")
    lines.append(f"- **语气**：{style.get('tone', '')}")
    lines.append(f"- **人称**：{style.get('voice', '')}")
    lines.append(f"- **人格**：{style.get('writing_persona', '')}")
    lines.append(f"- **目标字数**：{target_words}")
    lines.append("")
    black = style.get("blacklist") or {}
    if black.get("words"):
        lines.append(f"- **禁用词**：{'、'.join(black['words'])}")
    if black.get("topics"):
        lines.append(f"- **禁写话题**：{'、'.join(black['topics'])}")
    lines.append("")
    # ── 增长写作要求（2026-11-06 重构，唯一副本 growth/RULES.md）──
    # 旧版这里是 23 条散文规则（2026-10-28 / 10-31 复盘逐条加上去的），
    # 外加「必须引用或推进观点卡」「发布前独立 Elon 评审」「四个正文标签」。
    # 它们让稿子越来越像汇报材料：20 篇累计 63 阅读、CTR 0.19%。
    # 规范越厚，产出越不像会被点开的东西。现在全部删除，只留 6 条
    # 有平台实测支撑的约束 + 1 条机器可判的标题门。
    lines.append("## 写作要求（两把尺子，分开用）")
    lines.append("")
    lines.append("**读者是推荐流里正在为钱或工作处境发愁的技术人，没有前置上下文。**")
    lines.append("")
    lines.append("- **标题 / 选题归 CTR**：阅读量 = 展现量 × 点击率，头条按 CTR 赛马加推。")
    lines.append("  本账号 20 篇实测：展现 33,069、阅读 **63**、CTR **0.19%**、中位 2 阅读/篇。")
    lines.append("  平台数据说「完读率超 96% 同类、点击率只超 2% 同类」——留得住人，拉不来人。")
    lines.append("- **正文归文学**（`CRAFT.md`）：22 篇 **点赞 4 / 评论 0**，")
    lines.append("  完读率高却无人留一个字——读者懂了，没被击中。")
    lines.append("")
    lines.append("**别把两把尺子混用**：标题要省时间、给判断、能机械判定；")
    lines.append("正文要给一帧画面、一个在场的人、一处余味，且**不能机械判定**。")
    lines.append("")
    lines.append("### 标题（发布门会真的拒发，不是建议）")
    lines.append("1. 2~30 字；不含标题党禁用词。")
    lines.append("2. **不得以抽象指标收尾**（运维/留存/成本/效率/份额/营收/格局/趋势）。")
    lines.append("   实测：收在抽象指标上的 4 篇 CTR 0.09%，未收的 7 篇 0.31%（p=0.006）。")
    lines.append("3. **不得以裸百分号或裸统计数字收尾**——给了数但没给读者处境。")
    lines.append("   真实反例（0 阅读）：`想靠 AI 做副业的人：年入 10 万美元的只有 2.4%`。")
    lines.append("4. 必须能回答「一个具体的人读完会做什么」。优先用**读者处境 + 具体后果**，")
    lines.append("   而不是「事件 + 作者判断」。20 篇里 0 篇用问句——问句是完整未开发的维度，")
    lines.append("   至少试一条。三条过门正例：")
    lines.append("   - `被裁后我把简历里的「AI 经验」删了，面试反而多了 3 个`")
    lines.append("   - `打工人用 Cursor，为啥有人省了 2 小时？`")
    lines.append("   - `老板让我用 AI 写周报，我反而先删了这 3 件事`")
    lines.append("")
    lines.append("   写完后用 `python -m growth score-title '<标题>'` 自检；")
    lines.append("   `hard_fail` 非空 = 发布门会拒发，直接重写，不要提交后再改。")
    lines.append("")
    # ── 正文：作家视角（2026-11-06 第二轮重构，CRAFT.md）──
    # 上一轮这里放的是 6 条编辑视角的格式约束（首段≤38字、≤1500字、
    # 0~2 小标题、结尾给一件今天能做的动作）。它们对 CTR 有用，但把正文
    # 建成了「结构完好的分析」：22 篇实测 4 个赞、0 条评论，完读率却很高——
    # 读者懂了，没被击中。现在正文归文学，标题归 CTR，两把尺子分开。
    lines.append("### 正文：以作家的方式写（唯一副本 `CRAFT.md`）")
    lines.append("")
    lines.append("**编辑问「这篇要说什么」，作家问「读者放下手机后，脑子里剩下哪一帧」。**")
    lines.append("本账号 22 篇实测：场景词平均 1.36/篇（4 篇为 0）、感官词 1.09/篇、")
    lines.append("**21 篇没有一帧「人+动作+物件」**、**点赞 4 / 评论 0**。完读率超 96% 同类")
    lines.append("却无人留一个字——说明「读完了，但没被击中」。")
    lines.append("")
    lines.append("1. **单位是「一个可见的瞬间」，不是观点。** 观点会被忘，画面会留下。")
    lines.append("   每篇至少留一帧：一个具体的人 + 一个具体动作 + 一个具体物件。")
    lines.append("   反例：`任务被自动化，训练管道就断了。`")
    lines.append("   正例：`现在没人再给他一沓凭证。AI 一次就给对，他连错长什么样都没见过。`")
    lines.append("2. **让判断从场面里长出来**，别先给结论再补证据。读者自己看出来的，")
    lines.append("   比被告知的结实得多。开场钩子仍按上面「首段一句判断」走（那是 CTR 的活），")
    lines.append("   第二段起换成叙述的顺序。")
    lines.append("3. **叙述者要回到现场，但在场 ≠ 编造经历。** 旧稿里的「我」九成是")
    lines.append("   `我推的 / 我算的 / 我没核实到`——站在稿子外面做批注。三条不撒谎的路径：")
    lines.append("   写读者的在场（「你打开…那一秒」）、写报道里真实的人、写物的在场。")
    lines.append("   **不得虚构作者自传**（「我去年带过一个实习生」仍是禁区）。")
    lines.append("4. **节奏不是均匀，是呼吸。** 22 篇段落长度 CV 仅 0.44、单句成段平均 2 段。")
    lines.append("   该短的地方敢只放一句，该长的地方敢撑满。均匀本身就是最重的 AI 味。")
    lines.append("5. **收尾留下余味，不是待办。** 上一轮把结尾定成「给一件今天能做的事」，")
    lines.append("   那对 CTR 没错，但 20 篇 0 评论说明它把每篇都收成了说明书最后一行。")
    lines.append("   改成一个没说尽的画面或一句把读者放进去的话：")
    lines.append("   `三年后，会有人拿着一份 AI 给得又快又漂亮的结果来问你：这样行吗。`")
    lines.append("")
    lines.append("   写完可用 `python -m growth craft <稿子>` 照一下：它**只观察、不评分、")
    lines.append("   不拦发**，把画面/感官/在场/节奏量给你看。别把它接成硬门（ADR-0069）。")
    lines.append("   真实前后对照见 `growth/data/craft-rewrite-2026-11-05.md`，")
    lines.append("   `python -m growth craft-compare` 可复测。")
    lines.append("")
    lines.append("### 选题（需求侧，不是供给侧）")
    lines.append("6. 只问一句：**一个正在为工作/钱发愁的人，会在信息流里点开它吗？**")
    lines.append("   行业概览 / 趋势综述 / 纯技术参数 / 「标志着…进入新阶段」一律不写。")
    lines.append("   技术细节是支撑钱判断的证据，不是主题。")
    lines.append("7. 不要求续写任何观点卡、不引用自己上一篇、不复述认知演化史。")
    lines.append("   推荐流读者没读过上一篇，续写 = 重复 + 看不懂。")
    lines.append("")
    lines.append("### 素材纪律（两层共有的硬门，造假直接归零）")
    lines.append("8. 只使用「真实素材锚点」里给出的内容；不得补写未提供的数字、引述、")
    lines.append("   案例或个人经历。区分事实、推断与个人意见。")
    lines.append("9. 篇幅往短端写（平台中位 1504 字、我们中位 2343 字）；")
    lines.append("   小标题 0~2 个；不写「如图」「见下图」（本链路无正文插图能力）。")
    lines.append("   这些是格式，不是写法——达标不等于有人读。")
    lines.append("")
    # 从 growth 引擎取一份机器可判的标题打分示例，让规则有真实消费者
    try:
        eng = _load_growth_engine()
        example = eng.CONFIG["title_publish_gate"]
        lines.append(f"> 标题打分发布门 = {example} 分（growth/engine.py::score_title）。")
        lines.append("> 打分只用于 `growth plan` 阶段的排序，不在发布门拦发——")
        lines.append("> 它是未经验证的先验，不能换成方向重犯 ADR-0069 的错。")
    except Exception:
        pass
    lines.append("")

    # ── 回流指令（2026-11-06 重构，替换旧 Elon 评审 + 四个正文标签）──
    # 旧版在这里要求「发布前起独立子智能体做 Elon 评审」并写四个只打标签、
    # 不拦发的正文结构标签。两者都不产生点击：一个是流程关卡，一个是
    # 「记录了但没有消费者」。现在换成唯一有消费者的动作：读回 CTR 并改明天。
    lines.append("### 发布后必做（唯一不可省的动作）")
    lines.append("")
    lines.append("发布当天/次日跑 `python -m growth review`，读回真实展现与阅读：")
    lines.append("- CTR ≥ 0.5% 且展现 ≥ 200 的标题 = 赢家，复制它的**结构**（不是文字）写下一篇；")
    lines.append("- CTR < 0.3% 的 = 停投，写回 `growth/data/ctr-log.jsonl` 作负样本；")
    lines.append("- 单条展现 > 5000 = 进大池信号，当天把资源全压到该选题。")
    lines.append("**没有这一步，数据没改变明天的动作，整条回路就是断的。**")
    lines.append("")

    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 wewrite brief（选题包）")
    ap.add_argument("--decision", required=True, help="分拣决策 JSON")
    ap.add_argument("--out", default=None, help="brief 输出路径")
    ap.add_argument("--words", default="1200-1800", help="目标字数")
    args = ap.parse_args()

    root = repo_root()
    raw = json.loads(Path(args.decision).read_text(encoding="utf-8"))
    decision = raw.get("decision", raw)

    # 载入对应卡（continue/skip 时）
    card = None
    cf = decision.get("card_file")
    if cf:
        cpath = root / "knowledge" / "cards" / cf
        if cpath.exists():
            card = load_card(cpath)
        else:
            print(f"警告：决策引用的卡不存在：{cf}", file=sys.stderr)

    # 载入风格（yaml 极简解析，只取需要的标量）
    style: dict = {}
    spath = root / ".wewrite" / "style.yaml"
    if spath.exists():
        txt = spath.read_text(encoding="utf-8")
        for k in ("name", "industry", "target_audience", "tone", "voice", "writing_persona"):
            m = re.search(rf'^{k}:\s*"?([^"\n]+)"?', txt, re.M)
            if m:
                style[k] = m.group(1).strip()

        # 黑名单必须**限定在 blacklist 块内**解析。
        # 注意：顶层还有 content 方向的 `topics:`，若不加限定会误取成"禁写话题"
        # ——那会让写作模型避开我们最想写的方向。
        bl = re.search(r"^blacklist:\s*$((?:\n[ \t]+.*|\n)*)", txt, re.M)
        blk = bl.group(1) if bl else ""
        wm = re.search(r"^[ \t]+words:\s*\n((?:[ \t]+-[ \t]*.+\n)+)", blk, re.M)
        tm = re.search(r"^[ \t]+topics:\s*\n((?:[ \t]+-[ \t]*.+\n)+)", blk, re.M)
        style["blacklist"] = {
            "words": [l.strip()[2:].strip().strip('"') for l in wm.group(1).splitlines()] if wm else [],
            "topics": [l.strip()[2:].strip().strip('"') for l in tm.group(1).splitlines()] if tm else [],
        }

    brief = build_brief(decision, card, style, args.words)

    now = datetime.now(CST)
    out = Path(args.out) if args.out else root / ".newsagg" / "briefs" / f"{now:%Y-%m-%d}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(brief, encoding="utf-8")

    print(json.dumps({
        "ok": True, "out": str(out),
        "card": card["file"] if card else None,
        "issue": (card or {}).get("issue") or decision.get("new_issue"),
        "chars": len(brief),
        "evidence_count": len((decision.get("event") or {}).get("key_evidence") or []),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
