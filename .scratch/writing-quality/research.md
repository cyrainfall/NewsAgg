# 如何写出一篇高质量的文章

**NewsAgg 长文写作研究** · 2026-12-17  
**对象**：今日头条每日一篇 800–1500 字中文科技/AI 评论  
**触发**：2026-12-16 演练稿被用户判为「写作手法不合适」

> 一句话结论：12-16 稿的问题不是「文笔不够好」，而是一篇**用二手转述支撑的 372 字格言体社论**。它满足了「可被反驳的判断」这条规则的外形，却没有完成它的实质：没有真实的反对方，没有理由，没有一手证据，没有现场，也没有一个真正的结尾。高质量长文要同时做到：**一个真实的判断 × 一手可核的材料 × 一个能看见的现场 × 一次认真的改写**。下文每条外部主张都给出处；项目内文件只作上下文，单独标注为「内部」。

## 0. 对 2026-12-16 演练稿的诊断

### 0.1 先量尺寸

统计口径：正文去掉标题与 `## 元信息` 后，按汉字（`\u4e00-\u9fff`）计；段落按空行分隔。

| 观测 | 实测 | 参照（见 §3） |
|---|---|---|
| 正文汉字 | **372**（连标题 387；正文 466 个非空白字符） | 项目目标 800–1500 字 |
| 段落 | 7 段，每段 1–3 句，平均约 53 字 | 有展开、有推进 |
| 具名人物 | 0（没有研究者、工程师、评审人） | 至少一个真实的人或角色 |
| 具体场景 | 0（只有一句泛化的「打开 diff」） | 至少一帧人+动作+物 |
| 可核数据 | 只有 Hacker News 的 334 分 / 471 条评论 | 至少一个研究数据或文件细节 |
| 一手来源 | 未引用；正文无链接 | 至少一个一手来源 |
| 标题 | 与来源标题同义改写 | 题文相符、有本文角度 |
| 结尾 | 反问 + 对读者下指令 | 停在材料 / 画面 / 后果 |

补充两点：

- 334 分 / 471 条评论是真实的：Hacker News Algolia API 返回 item `50538303`，`points: 334`、`num_comments: 471`，创建于 2026-11-17。问题不是这个数字错了，而是**它不构成对判断的论证**。
- 正文唯一像「数据」的另一个「三分钟」出自文末的假设引语（「AI 写的，三分钟就出来了」），不是事实证据。

### 0.2 九个具体毛病

1. **假分歧：反对了一个不在场的「主流」。**  
   稿中证据：标题《AI写代码变快了，瓶颈挪到了代码评审》与首句「主流说AI让写代码变快了；我不同意——它只是把堵点从『写』挪到了『看』。」  
   问题：「写代码变快」和「瓶颈转到评审」可以同时成立；来源论文的摘要正是同时说「AI 显著增加代码产出」和「评审成为瓶颈」。这句话没有反对来源结论，只是给来源标题换了个中文说法。它反对的「主流」没有名字、没有出处、没有可核原话；按仓库旧判据（ADR-0097，内部）「反方 / 分歧 / 理由」三段，这篇只有前两段，还缺「因为」，而反方是虚构的。  
   依据：S6（有用的写作要告诉读者不知道的东西）、S9（先有立场再辩护的写作会「bluster」和「hand-wave」）、S2（真实的分歧感来自真实的对象，不是修辞）。

2. **来源悬空：把「哈佛研究者」当成不需要名字的权威。**  
   稿中证据：「哈佛研究者的发现被发到 Hacker News……334 分、471 条评论」；正文无链接，链接只在 `## 元信息` 里的一篇二手报道中。  
   问题：研究是谁做的、论文叫什么、样本多大、衡量什么、有什么限制——一个都没有。读者无法核，编辑也无法核；「哈佛研究者」四个字只是借权威的光。正文完全没有提到论文本身。  
   依据：S13（AP：任何可争议的内容都要归因；对匿名来源，"simply quoting 'a source' is not allowed"；不能把新闻稿原样发出，要判断可信度、补充其他来源再写自己的稿子）、S15a（平台：鼓励有明确信源的真实内容）、S15e（平台：真实客观，有理有据，可靠信源支撑）。

3. **热度当证据：334 分证明的是「有人讨论」。**  
   稿中证据：「讨论的热度比很多模型发布新闻都高。」  
   问题：热度最多证明话题有人关心，不能证明判断为真；它甚至不说明原帖读懂了论文。把互动数放进「我发现」的位置，是拿注意力替代论证。  
   依据：S12（Popper：确认很容易找，只有冒风险、可能被推翻的检验才算数）、S6（「正确」只是第一条件，还要重要、新颖、强）。

4. **死喻和格言代替机制：「评审是心算」「账单的结构变了」「漏过评审的 bug 依然是全价」「签字的门槛」。**  
   问题：每一个比喻都在暗示一个原因，却没有一个被说出来。评审为什么变慢？是排队变长、每次读得更慢、还是返工更多？「心算」回答不了；「账单的结构」也回答不了。这段话读起来像分析，实际上没有可验证的因果链。  
   依据：S1（Orwell：死喻和现成短语省掉了思考；「含义选择词，而不是词选择含义」）、S14（「不要以为可以用长词、陈旧的比喻或学术黑话来掩盖思想的缺席」）、S4（清楚的想法先于清楚的文字）。

5. **没有出处的断言：「上线前发现的 bug 少了」「交付速度越快，压在评审这一关的改动越多」「AI 把写代码的门槛降到很低」。**  
   问题：没有数据、没有出处，也没有说明这是自己的推断。其中「上线前发现的 bug 少了」在它所转述的论文里找不到对应结论；论文把 `bug rate` 定义为收到评论或被阻止合并的 PR 占比，和「上线前发现的 bug」不是同一个量。把判断和事实混在一起写，读者会把它当成事实。  
   依据：S13（归因；不得编造）、S15e（真实客观，有理有据，避免编造、夸张或违反常识）、S3（论证也要给具体实例）、S17（论文的实际口径）。

6. **没有现场，也没有人。**  
   问题：全篇只有「人要做的是打开 diff」这一句泛化的工作描述；没有一位具名的人，没有一处具体的时间、地点、改动或对话。读者看不见评审发生的样子，只能看见作者对评审的判断。  
   依据：S16（Chekhov：抓住小细节，让读者闭上眼能看见画面）、S4（非虚构靠人的元素、引语和地点活起来；「每个事件都发生在某个地方」）、S3（具体、明确、可感，但只给「有意义」的细节）、S1（抽象对象会让现成语言接管你的意思）。

7. **七段并列结论，不是一篇文章。**  
   问题：7 段各自独立，每段 1–3 句；把中间任意两段删掉，读者仍能拿到同一个结论。文章没有开头—中段—结尾的推进，也没有从证据到判断的转折；它是一组排成列的格言。  
   依据：S14（文章应当有开头、中段和结尾；「事实要作为故事被选择和呈现」；「理想情况下删掉任何一句都会受损」）、S4（每一段应放大前一段）、S3（段落是单位，要有主题句和展开；`Omit needless words` 不等于全写短句）、S10（鲁迅：宁可把可作小说的材料缩成速写，决不把速写材料拉成小说）。

8. **结尾派活、升华。**  
   稿中证据：「下次看到某段代码『AI 写的，三分钟就出来了』，不妨先问一句：谁会在发布前逐行看过它。」  
   问题：它把负担交给读者，用一句反问代替了回答；这篇文章没有回答「谁会看」，也没给出任何检查它的办法。平台把「强行升华/反思」「小事扩写」列为 AI 低质内容；项目旧的写作规范也明确把收尾写成指令标为上一轮的错。  
   依据：S4（结尾应让读者略感意外又觉得恰当；「该停就停」；常回到开头的意象或用一句引语）、S15b（强行升华/反思、小事扩写属于低质 AI 写法）、I1（CRAFT.md：收尾留下余味，不派活）。

9. **标题复述来源，没有本文的角度。**  
   问题：《AI写代码变快了，瓶颈挪到了代码评审》基本是来源标题的中文版；「我不同意」的角度没有进入标题；标题只报了一个话题，没有给出具体张力，也没有交代谁受影响。  
   依据：S15e（题文契合，不偏不浮）、S15c（标题与正文内容高度相似且质量差，被列为低成本低质创作）、S15d（标题不低俗、不夸大、不猎奇）、S4（第一句要抓住读者，并给出「凭什么读」）、I4（平台长度 2–30 字；「抽象指标收尾」在 n=11 的实测里有负向信号）、I2（旧主语测试：标题主语应是具体的人，而非 AI/代码评审这类抽象名词；这是项目 CTR 假设，不是平台规则，见 §3.7）。

### 0.3 素材并不缺：同一主题的可用硬事实

`growth/data/research-2026-12-16.md` 第 23 行的「判断」与稿件首句几乎逐字相同——研究和写作没有给这句话补上任何证据，也没有修改它。同一主题的论文其实有大量可直接引用的硬事实（S17，作者 PDF 当前版 2026-12-16，标注为 Job Market Paper）：

- **样本**：655 家公司、720,542 名员工、4.45 亿条工作事件（GitHub、Jira、Google Calendar 数据），时间从 2021 年 1 月到 2026 年 8 月。
- **代码产量**：采用 AI 编程助手 12 个月后，代码行数 +30.4%、提交 +16.8%、PR +20.9%；代理工具在此基础上进一步增加（行数 +44.0%、提交 +36.0%、PR +35.7%）。
- **最终产出**：摘要原话 "small effects on final software output"（最终软件产出只有很小的变化），"no detectable effect on employment"（就业无可检测变化）。
- **瓶颈**：摘要原话 "Code review becomes the bottleneck. Code waits longer to reach a reviewer, spends longer in active review, and receives more requested changes."
- **评审细节**：AI 代理让每个 PR 的评审意见增加 0.629 条，相当于基线（1.63 条）的 38.6%；截至 2026 年 7 月，79.1% 的公司已在评审流程中使用 AI 工具，但只有 23.3% 的评审意见由 AI 生成，只有 10.8% 的 PR 收到至少一条 AI 评论。
- **限制**：数据来自工程分析平台 Jellyfish，是专有数据；论文是 Job Market Paper；论文写明数据合作方只审核了是否泄露商业信息，"it was not reviewed for its scientific content"。

同一份材料既能支撑标题判断（评审成为瓶颈），也能提供反方/边界（样本是使用该平台的公司、观察窗口有限、数据来自一家工程分析平台、作者声明结论不代表平台），还能提供数字、机制和限制。这些硬事实原稿一个都没有用，反而补了论文没有的「上线前发现的 bug 少了」。

### 0.4 这是回归，不是新病

仓库旧材料已经记录过同类问题：

- `archive/docs/CRAFT.md`：22 篇稿子「场景词平均 1.36、感官词平均 1.09、21/22 篇没有一帧人+动作+物」；稿子「读者理解了，但没有被击中」；并提出「让判断从场面里长出来」「收尾留下的不是指令，是余味」。
- `docs/adr/0097`：长文必须能说出「主流说 X；我不同意，因为 Y」，三段缺一不可；「命名不出反方，就说明在复述」。
- `docs/adr/0082`：全库 38 处「不是 X，是 Y」，0 处给出 X 的来源；12 篇里 9 篇以「边界声明」收尾、2 篇以行动句收尾——固定的结尾模板会稳定复制。

12-16 稿正好是这些旧诊断的合并版：没有场面、没有理由、没有来源，收尾派活。所以问题不只是「规则太少」，而是现在唯一留下的规则（「文章必须有一个可被反驳的判断」）**太容易被形式满足**：写一句「主流说 X，我不同意」就可以交差。修复方向不是再堆一堆散文规则，而是把判断必须带的四样东西固定下来：**真实的反方、理由、一手证据、反证条件**。

## 1. 研究范围、证据等级与工作定义

**工作定义（本报告）**：一篇高质量的 NewsAgg 长文 = 一个向读者提出并回答具体问题的判断 + 能在正文中被核验的一手材料 + 至少一个让读者看见事情的锚点 + 符合平台的题文底线 + 没有一句删掉会更好的话。它不等于高 CTR；CTR 另有标题、选题、账号权重和分发。本报告不声称「照此写就会爆」。

**证据等级**：

- **一手原典 / 作者本人文章**：Orwell、Zinsser、King、Paul Graham、鲁迅、Popper。Graham 的随笔取自作者本人站点；Zinsser 和 King 以书为准，引文另用可访问的全文/授权摘录核对；Strunk 用 1918 年原书（不是 White 修订的第四版）。
- **一流媒体的成文规范**：The Economist Style Guide、AP News Values and Principles。它们是「一流媒体对自己写作者的要求」，是工艺权威，不是 CTR 因果研究。
- **平台官方规范**：今日头条头条号 / 创作者小助手的公告与课堂文章（S15a–e）。它们定义的是内容治理底线与低质特征，不是文学评价。
- **研究事实**：Chen & Stratton 的工作论文（S17），只用于诊断原稿遗漏了哪些可核事实；它不是写作规范。

**边界**：这些材料主要是英文传统（外加鲁迅的中文传统），直接移到中文头条写作是「原则迁移」，不是经过中文平台实验验证的因果结论。我没有找到高质量研究证明本文的写法能提高今日头条 CTR；项目内部的 CTR 数据也只有 n=10–22，且受账号权重、展现量、时间等共线因素影响（见 I4、I1）。因此本报告把「质量」和「流量」分开：质量规则用于正文，流量假设留给标题/选题的实验。

## 2. 一手来源的八条结论

### 2.1 想清楚，才写得清楚：写作是对理解的测试

- **The Economist Style Guide (S14)**："The first requirement of The Economist is that it should be readily understandable. Clarity of writing usually follows clarity of thought. So think what you want to say, then say it as simply as possible."
- **William Zinsser (S4)**："Clear thinking becomes clear writing: one can't exist without the other. It is impossible for a muddy thinker to write good English."
- **Paul Graham (S8)**："Writing about something, even something you know well, usually shows you that you didn't know it as well as you thought. Putting ideas into words is a severe test."
- **George Orwell (S1)**："A scrupulous writer, in every sentence that he writes, will ask himself at least four questions, thus: What am I trying to say? What words will express it? What image or idiom will make it clearer? Is this image fresh enough to have an effect? And he will probably ask himself two more: Could I put it more shortly? Have I said anything that is avoidably ugly?"
- **指向**：如果你还不能不用比喻、不用大词地说清楚，你大概还没想清楚。先写出来测试自己，不要用现成短语代替理解。

### 2.2 判断要能被反驳，且不是你预先摆好的姿势

- **Karl Popper (S12)**："Every 'good' scientific theory is a prohibition: it forbids certain things to happen. The more a theory forbids, the better it is." / "A theory which is not refutable by any conceivable event is non-scientific. Irrefutability is not a virtue of a theory (as people often think) but a vice." / "the criterion of the scientific status of a theory is its falsifiability, or refutability, or testability."
- **Paul Graham (S6)**："Useful writing makes claims that are as strong as they can be made without becoming false." / "Useful writing tells people something true and important that they didn't already know, and tells them as unequivocally as possible." / 四个成分是 importance + novelty + correctness + strength。
- **Paul Graham (S9)**："An essay doesn't begin with a statement, but with a question." / 先有立场再辩护的写作会 "blustering through obstacles, and hand-waving your way across swampy ground"；文章应是 "a search for truth"。
- **George Orwell (S2)**："My starting point is always a feeling of partisanship, a sense of injustice." / "I write it because there is some lie that I want to expose, some fact to which I want to draw attention, and my initial concern is to get a hearing."
- **指向**：判断不是「我不同意」的姿态，而是一个排除了某些可能性的断言。要能说出一个观察：它出现，你的判断就错了。注意 Popper 的标准是用来区分科学与非科学的，不是好文章的标准；这里只借「可反驳」作为可检查性的形式——不可反驳不等于无意义，但一个不可反驳的评论，读者无法检验。

### 2.3 用一手、可核、可归因的事实，不用氛围

- **AP (S13)**："Anything in the AP news report that could reasonably be disputed should be attributed." / 对匿名来源："simply quoting 'a source' is not allowed." / 对新闻稿："Under no circumstances can news releases be published in their original form; we can use information, quotes and properly cleared images from releases, but we must judge the material's credibility, augment it with information from other sources, and then prepare our own stories, with the release material duly credited." / "Nothing in our news report – words, photos, graphics, sound or video – may be fabricated."
- **Popper (S12)**："It is easy to obtain confirmations, or verifications, for nearly every theory — if we look for confirmations." / "Confirmations should count only if they are the result of risky predictions."
- **The Economist Style Guide (S14)**："Introduce the facts as you tell the story." / "Do not imagine that you can disguise the absence of thought with long words, stale metaphors or the empty jargon of academics."
- **今日头条 (S15a, S15e)**："✅ 鼓励有明确信源的真实内容"；"确保内容有可靠信源支撑，避免编造、夸张或违反常识的表述，让内容还原真实，通过对事件背景、发展逻辑的客观呈现……"
- **指向**：先读一手，再写；二手只用于找到原文。正文第一次出现来源时写清作者、机构、文件名、日期、样本；互动数据不列入证据栏。引用新闻稿/研究时，要判断可信度、补充其他来源、写自己的稿子，不是把来源「翻译」一遍。

### 2.4 现场、人物、细节：只给有意义的细节

- **Chekhov 1886 年致兄长信（S16，1954 年英译本转引）**："In descriptions of Nature one must seize on small details, grouping them so that when the reader closes his eyes he gets a picture. For instance, you'll have a moonlit night if you write that on the mill dam a piece of glass from a broken bottle glittered like a bright little star, and that the black shadow of a dog or a wolf rolled past like a ball." 注：流传的「Don't tell me the moon is shining; show me the glint of light on broken glass」是后来的压缩改写，不是原信原句。
- **William Zinsser (S4)**："Whatever form of nonfiction you write, it will come alive in proportion to the number of 'quotes' you can weave into it as you go along." / "People and places are the twin pillars on which most nonfiction is built. Every human event happens somewhere, and the reader wants to know what that somewhere was like."
- **Strunk (S3)**："Prefer the specific to the general, the definite to the vague, the concrete to the abstract." / "not that every detail is given; that would be impossible, as well as to no purpose; but that all the significant details are given."
- **Orwell (S1)**："When you think of a concrete object, you think wordlessly, and then, if you want to describe the thing you have been visualising, you probably hunt about until you find the exact words that seem to fit it." 抽象词则容易让 "the existing dialect" 冲进来，替你思考。
- **指向**：「show, don't tell」不是不解释；它要求先用可感的细节（真实的人、物、动作、引语、过程）让读者看见，再告诉他这意味着什么。细节必须**有意义**——删掉它，读者对论证的理解会变。不能为了有画面而编造现场。

### 2.5 文章是一个整体，不是金句拼盘

- **The Economist Style Guide (S14)**："Articles in The Economist should be like essays, in that they have a beginning, a middle and an end. They should not be mere bits of information stitched together. Each should be a coherent whole, a series of paragraphs that follow logically in order and, ideally, will suffer if even one sentence is cut out." / "it is up to you to provide the ideas, analysis and argument that bind the elements of the article together. That is the hard part."
- **William Zinsser (S4)**："Every paragraph should amplify the one that preceded it."
- **Strunk (S3)**：段落是构成单位，一段一个话题；主题句在段首或段首附近，后面的句子解释、证明或展开它；段末句「either emphasizes the thought of the topic sentence or states some important consequence」；"Ending with a digression, or with an unimportant detail, is particularly to be avoided."
- **鲁迅 (S10)**："宁可将可作小说的材料缩成 Sketch，决不将 Sketch 材料拉成小说。"
- **指向**：一篇一个中心。每段只做一件事，并且推进；删掉不推进的段落。短不是天然有力——Strunk 在讲"省略"时专门说过，这不是要求 "make all his sentences short, or that he avoid all detail"。

### 2.6 开头立即进入事情；结尾停在该停的地方

- **The Economist Style Guide (S14)**："Catch the attention of the reader and then get straight into the article. Do not spend several sentences clearing your throat, setting the scene or sketching in the background. Introduce the facts as you tell the story and hold the reader by the way you unfold the tale and by a fresh but unpretentious use of language."
- **William Zinsser (S4)**："The most important sentence in any article is the first one. If it doesn't induce the reader to proceed to the second sentence, your article is dead." / "Readers want to know—very soon—what's in it for them. Therefore your lead must capture the reader immediately and force him to keep reading. It must cajole him with freshness, or novelty, or paradox, or humor, or surprise, or with an unusual idea, or an interesting fact, or a question." / "Next the lead must do some real work. It must provide hard details that tell the reader why the piece was written and why he ought to read it."
- **William Zinsser (S4) 论结尾**："The perfect ending should take your readers slightly by surprise and yet seem exactly right." / "when you're ready to stop, stop. If you have presented all the facts and made the point you want to make, look for the nearest exit." / "Ideally they should encapsulate the idea of the piece and conclude with a sentence that jolts us with its fitness or unexpectedness." / "Something I often do in my own work is to bring the story full circle—to strike at the end an echo of a note that was sounded at the beginning." / "what usually works best is a quotation."
- **今日头条 (S15b)**：AI 低质内容包括「强行升华/反思」「小事扩写」「无效展开」。
- **指向**：开头不要做背景介绍；用具体事实、场景、真实引语或一个你会回答的问题切入。结尾不要总结全文、不要说教、不要派活；停在一个具体画面、引语、后果或回环上。

### 2.7 语言：日常词、主动语态、具体动词；删掉装出来的深刻

- **George Orwell (S1) 六条规则**："i. Never use a metaphor, simile or other figure of speech which you are used to seeing in print. ii. Never use a long word where a short one will do. iii. If it is possible to cut a word out, always cut it out. iv. Never use the passive where you can use the active. v. Never use a foreign phrase, a scientific word or a jargon word if you can think of an everyday English equivalent. vi. Break any of these rules sooner than say anything outright barbarous." 另有："In prose, the worst thing one can do with words is to surrender to them." / "The great enemy of clear language is insincerity." / 死喻之所以危险，是它 "save much mental effort, at the cost of leaving your meaning vague, not only for your reader but for yourself."
- **Stephen King (S5)**："The adverb is not your friend." / "I believe the road to hell is paved with adverbs, and I will shout it from the rooftops." / "Adverbs, like the passive voice, seem to have been created with the timid writer in mind." / "kill your darlings, kill your darlings, even when it breaks your egocentric little scribbler's heart, kill your darlings."
- **William Zinsser (S4)**："Clutter is the disease of American writing." / "the secret of good writing is to strip every sentence to its cleanest components." / "the essence of writing is rewriting."
- **Paul Graham (S7)**："Here's a simple trick for getting more people to read what you write: write in spoken language." / "Before I publish a new essay, I read it out loud and fix everything that doesn't sound like conversation."
- **鲁迅 (S11)**："『白描』却并没有秘诀。如果要说有，也不过是和障眼法反一调：有真意，去粉饰，少做作，勿卖弄而已。" 又 (S10)："不生造除自己之外，谁也不懂的形容词之类。"
- **The Economist Style Guide (S14)**："Use the language of everyday speech, not that of spokesmen, lawyers or bureaucrats." / "Unadorned, unfancy prose is usually all you need." / "Read through your writing several times. Edit it ruthlessly… Avoid repetition. Cut out anything superfluous."
- **指向**：用日常词、主动语态和具体动词；删掉套话、副词、空转的名词化。读出声；「不是 X，是 Y」这一句式若无真实的 X 和出处，就不要用。

### 2.8 平台底线：官方明确点名的低质特征

- **S15a（「四要四不要」）**："一、要真实，不要虚假……✅ 鼓励有明确信源的真实内容"；"三、要新知，不要翻炒……✅ 鼓励让读者有所新知的内容……提供认知增量"；"四、要真知，不要标题党……❌货不对板的标题党……✅ 鼓励能让读者感到题文相符的内容。"
- **S15b（AI 低质治理公告）**："（一）内容有效信息少，通篇模版化的盘点类AI写作：包含但不限于内容存在『套路化盘点、强行升华/反思、逻辑混乱、连贯性差、小事扩写、无效展开、机器仿人』等问题。"
- **S15c（创作者小课堂）**："低成本创作的形式包括但不限于：标题与正文内容高度相似且内容质量差；持续发布包含编造、夸张、违反常识等低质的故事内容；标题或正文内容高度相似且包含无意义数字盘点或简单信息罗列等低质内容。" 同一篇还鼓励"有独特观点""对素材进行系统梳理、提炼分析，融入个人思考与见解，形成有深度的内容"。
- **S15d（封面和标题治理）**："部分用户受流量利益驱使，无视平台规范，刻意发布封面和标题低俗、夸大、猎奇的低质内容"；"封面标题党：通过夸张、恐吓式大字报作为封面，误导用户"。
- **S15e（低质账号治理）**："真实客观，有理有据：……确保内容有可靠信源支撑，避免编造、夸张或违反常识的表述，让内容还原真实，通过对事件背景、发展逻辑的客观呈现……"；"主题明确，主旨清晰"；"题文契合，不偏不浮：……避免使用夸张、歧义或模糊等表述风格"。
- **指向**：这些是治理底线，不是文学理论；但它们给出了非常具体的「不要写」清单：标题与正文高度相似、无意义数字盘点、强行升华/反思、小事扩写、无效展开、编造/夸张/标题党。它们与本稿的病症直接对应。

## 3. 可直接执行的中文长文写法

### 3.1 动笔前：一张「判断卡」（唯一硬前置）

动笔前先填这张卡。填不满，不要开始写；补材料、缩小问题或换选题。旧规则「主流说 X；我不同意，因为 Y」的精神保留，但把它升级成可检查的七格：

| 字段 | 要求 | 不通过的样子 |
|---|---|---|
| **真实的反方** | 谁（可点名的人/机构/一篇具体文章）在什么场合说了 X？给出处。不能写「主流」「很多人」 | 「主流说 AI 让写代码变快」 |
| **你的判断** | 一句话；有对象、范围、时间；不是「我不同意」，而是「我认为……」 | 「AI 改变了编程」 |
| **理由** | 机制 A→B→C；不是比喻 | 「因为评审是心算」 |
| **证据** | 至少 1 个一手来源 + 具体数字/文件/引文；注明它支持哪一句 | 只给 HN 分数 |
| **反证条件** | 如果观察到什么，你的判断就错了？ | 没有 |
| **现场/锚点** | 一个真实的人+动作+物、文件细节，或读者工作现场；不能编 | 「打开 diff」这类泛化句 |
| **新增量** | 相对来源，这个判断新增了什么？机制/边界/含义/预测/反例 | 来源标题的中文改写 |

**判断的三档（以本题为例）**：

- 太宽、无法反驳：「AI 会改变编程行业。」
- 只是复述来源：「AI 让代码评审成为瓶颈。」——真，但来源已经说了，novelty 为 0。
- 可用的判断：「在这 655 家已采用 AI 工具的公司样本、2021–2026 年的数据里，AI 提高的是代码产量，不是最终交付；新增代码卡在评审。如果评审不是瓶颈，代码产量的上升应更多转化为交付；如果后续样本里采用代理的公司任务完成数显著上升，或评审等待时间没有变长，这个判断就被削弱。」——有范围、有机制、有可被反驳的预测。

**不要制造分歧。** 如果你同意来源，仍然可以写——但你的判断必须往前走一步：给出机制、边界（它在哪失效）、含义（对谁意味着什么）、预测（下一步应看到什么）或反例。Paul Graham 说「有用的写作要告诉读者不知道的东西」（S6）；把来源的标题翻成中文，不满足这一条。Orwell 说他的起点是真实的分歧感（S2）——不是「我必须假装不同意」。同时，Graham 也提醒：真正的文章往往从问题开始，写到后面才知道结论（S9）；所以这张卡是「假设卡」：研究后可以修改。**允许修改判断，不允许不写判断。**

**关于「我」**：用「我」只写你真正做过的判断、核过的材料、做过的推断；不要写虚构经历。推断要露出推断的样子：「这几项数字摆在一起，指向一件源里没写的事……」（S1、S13；内部 CRAFT 也有同样要求）。

依据：S6、S9、S2、S12；内部 I2 的「反方 / 分歧 / 理由」三段要求。

### 3.2 证据：判断的地基，不是判断的化妆

**先读一手，再动笔。**

1. **找到原文**：论文读摘要 + 样本 + 方法 + 关键结果 + 限制；文件读原文；事件读当事方/官方通报。二手报道只用于找到原文，不直接作为最终依据。
2. **给足识别信息**：作者/机构、标题、日期/版本、样本、单位；正文第一次出现时就写清，不能只放文末链接。AP 的要求是「任何可争议的内容都要归因」（S13）；平台的要求是「明确信源」「可靠信源支撑」（S15a、S15e）。
3. **区分一手与二手**：一手是数据/原始文件/当事方原话；二手是转述、分析、博客。二手数字若与一手版本不一致，以一手为准，并注明版本。本报告核对时，二手摘要与论文当前版的样本量就不一致——这正是不能直接引用二手的原因。
4. **把限制写进正文**：样本是谁、时间多长、什么数据、有没有利益关系、是否同行评审。限制不是「免责声明」，它是判断的边界，也是新信息（S6、S13）。S17 的「Job Market Paper / 专有数据 / 合作方未审科学内容」如果写进稿子，文章的可信度和深度都会立刻不同。
5. **互动数据不是证据**：HN 分数、阅读量、点赞只能说明「有人讨论/点开」，不能说明判断为真（S12）。可以拿它当钩子，不能放在论证的位置。
6. **数字必须服务论证**：单位、样本、时间、它支持哪一句、它**不支持**哪一句。平台明确把「无意义数字盘点或简单信息罗列」列为低质内容（S15c）；Strunk 也要求「particular instances」（S3）。
7. **至少一个最强反方 + 回应**：反方要写成最强版本，别打稻草人。比如对 S17，一个像样的反方是：「这只是使用某分析平台的公司、观察窗口有限的工作论文；企业还在学习，长期随着流程调整，瓶颈可能消失。」回应可以是：论文的长期模拟也说明，如果评审瓶颈持续，效果会更小；所以它给出的不是「所有公司都变慢」的定律，而是「在评审不扩容的情况下」的机制。这反而让判断更精确。
8. **不编造**：不编人物、引语、经历、场景。AP 的"不得编造"（S13）与项目的真实锚点要求一致。无法核实的现场，宁可不用。
9. **来源卡**（每篇长文至少一份）：

```text
出处（作者/机构/日期/标题/版本）：
一手还是二手：
样本 / 范围：
关键数字（含单位）：
它支持哪一句：
它不能支持哪一句：
限制 / 利益关系 / 是否同行评审：
```

**特别提醒**：S17 这类研究是「公司层面、特定平台样本、两个工具世代」的研究；不能写成「所有程序员都变慢」或「AI 让交付变慢」。摘要说的是 "small effects"（很小），不是 "no effect"；说成「没有影响」也是不准确。原稿的「上线前发现的 bug 少了」属于没有找到对应测量的句子——要么找到，要么删，要么写成推测并标注。

依据：S13、S12、S6、S3、S15a/c/e、S17；内部 I1。

### 3.3 开头：让陌生人读到第二句

- **第一句的检验**（S4、S14）：它能让读者想问/想看下一句吗？它含有一个只属于这篇的具体东西（人、数字、文件、动作、引语、一个会回答的问题）吗？把第一段删掉，文章会损失什么？如果第一段只是「随着 AI 的发展……」，删掉它。
- **不要做的开头**：花几句「清嗓子」、铺背景、下定义、写「在当今时代」、写没有出处的「主流说」、写「我不同意」却没有「因为」。Economist 的要求很直接：**"get straight into the article. Do not spend several sentences clearing your throat, setting the scene or sketching in the background."**（S14）
- **可用的开头类型**：
  1. **硬事实的异常组合**：用来源里的具体数字形成张力。例：「AI 编程助手用了 12 个月，代码行数多了 30.4%，最终交付的软件产出却只有很小的变化。」（S17）
  2. **真实场景/过程**：不是「某年某月某地」，而是一个真实的人、文件或过程细节；没有就找，不能编。
  3. **真实引语**：引用来源中的原话，或者你反对的那个人/机构的原话。引用必须准确、有出处。
  4. **一个你会回答的问题**：可以，但正文必须给出答案；问题型标题也必须用数字/事实回答（内部旧规则）。
- **首段 38 字规则**（内部 I7）：如果保留它，那 38 字里的判断必须有具体对象，不能是「AI 让写代码变快了」这种所有人都能说的句子。可以改成「AI 让代码多了三成，交付没跟上」这类带锚点的判断，然后第二段立刻给出一手事实。注意：38 字规则来自项目内部的 CTR 假设，不是外部通例；是否保留由项目用数据决定。Zinsser 对「引导」的要求是：不仅要抓人，还要给出**硬细节**，告诉读者为什么值得读（S4）。
- **钩子和判断的关系**：与旧 CRAFT 的分工一致——首段可以用一句带具体对象的短判断做钩子，但它只是待证明的假设；第二段起立刻给出场景/事实/证据，让判断被材料检验。不要把首段那句判断当成必须辩护的结论，更不要为了它去虚构分歧（I1、I2）。

### 3.4 人物、场景、细节：让判断从材料里长出来

**三种不撒谎的「在场」路径**（适应当前项目不能做采访、不能编造经历的条件）：

1. **写真实的人**：论文作者、被报道的人、公开材料里的真实角色。写清他们做了什么、说了什么，有出处。
2. **写物的在场 / 过程的现场**：PR、diff、Jira issue、等待时间、评审意见数、一份文件、一个公告。把流程拆成具体阶段，比「评审是心算」有力得多。例：论文把评审拆成「PR 打开到第一次评论」「第一次评论到合并」「每个 PR 收到多少条评论」——这就是一个可核的现场（S17）。
3. **写读者的在场**：第二人称、读者熟悉的工作瞬间。可以写「你打开一份 800 行的 diff」，但必须精准、可辨认，不能编造一个具体人的故事；它是对读者处境的描述，不是「我有个朋友」。

**细节的价值检验**（S3）：删掉这个细节，读者对判断的理解会变吗？会，它承担论证；不会，它只是装饰，删掉。**只有有意义的细节**才值得写——不是所有细节。

**展示与解释的关系**：Chekhov 的信要求用小细节让读者「闭上眼能看见画面」（S16）；但文章仍然需要判断。好的顺序是：先让读者看见事实/过程，再让判断从里面长出来；不是先抛一个格言，再补一个场景（S9 批评的正是「先有立场再辩护」的写法）。Economist 说的「不要花几句设置场景」（S14）指的是与论证无关的背景铺垫；如果场景/过程本身就是证据（例如评审的三段耗时），就把它作为故事讲，而不是当开场布景。原稿有判断、没有场景；它的问题不是「解释太多」，而是**没有任何可看的材料**，解释也只是比喻。

**不能做的事**：编造引语、人物、经历、场景；把模糊的「有人说」写成事实；把推测写成论文结论。AP 明确禁止编造（S13）；项目旧规范也禁止虚构经历（I1）。

### 3.5 结构、段落、节奏

**最小合格骨架**（800–1500 字；字数预算只是参考，不是八股）：

| 段落功能 | 参考字数 | 必须完成的事 |
|---|---|---|
| 1. 钩子 + 初步判断 | 120–180 | 具体锚点 + 一个值得看下去的判断 |
| 2. 分歧 / 为什么现在 / 本文要回答什么 | 100–150 | 真实的反方；读者为什么该关心 |
| 3. 核心证据 + 机制 | 250–350 | 一手数据/文件；A→B→C 的因果链 |
| 4. 最强反方 / 材料限制 + 回应 | 150–250 | 证明你懂反方；给判断划边界 |
| 5. 推进：含义 / 第二个证据 / 反直觉后果 | 200–300 | 不只是重复第一段；把「所以呢」说出来 |
| 6. 结尾 | ≤100 | 画面 / 引语 / 回环 / 后果；不派活 |

**段落规则**：

- 一段一个功能；段首让读者知道这段要做什么；段末把话题推到下一段（S3、S4、S14）。
- 「删段测试」（S14）：删掉这一段，文章是否受损？如果论证照旧成立，删掉或并入别段。Economist 说好的文章 "will suffer if even one sentence is cut out"。
- **不要「一段一句金句」的连续体**。原稿 7 段都是 1–3 句的结论；这是把 7 条推文排成一列，不是长文的呼吸。短段应当用于转折/强调，而不是每一段都收在一个警句上。
- **不要把「省略」误解成「只写短句」**。Strunk 在讲 `Omit needless words` 时明确说，这不是要求 "make all his sentences short, or that he avoid all detail and treat his subjects only in outline, but that he make every word tell"（S3）。该短则短，该长（证据、机制、反方）则长。
- **文章不是格言集**：S14 要求 "beginning, middle and an end" 和 "ideas, analysis and argument" 把材料绑在一起；Zinsser 要求每段放大前一段（S4）。鲁迅说，不要把速写拉成小说（S10）——372 字撑不起 800–1500 字，要么补材料，要么换选题；不要用格言浇水。

**修订流程**（S4、S5、S6、S7、S8、S10）：

1. **快写初稿**：先把判断、证据、现场、反方写出来；不要边写边抛光。Graham 的做法是 "loose, then tight"（S6）。
2. **事实校对**：每个事实性断言对应来源；推断标为推断；检查数字、单位、版本、引语。
3. **陌生人测试**（S8）：假装是一个完全不知道你脑子里想什么的读者，只读你写下的字。"Does it seem correct? Does it seem complete?" 如果你漏了 x 或限定不够，就补上。
4. **删减**：删掉开头的清嗓子、重复的观点、无功能的形容词/副词、空转的名词化；但不要删掉承担论证的细节（S1、S5、S14、S10）。鲁迅：写完至少看两遍，把可有可无的字、句、段毫不可惜地删去（S10）。
5. **读出声**（S7）：不像对朋友说话的句子改掉；不像口语节奏的术语换成日常词（但不要为了口语而变得油滑）。
6. **换视角**：把「不是 X，是 Y」、对称金句、每段警句逐条检查；如果 X 没有真实出处，删掉这个反转（S1；内部 I3 的 38/0 数据）。
7. **最后才定标题**：见 §3.7。

### 3.6 结尾：停在该停的地方

- **判断结尾好坏的标准**（S4）：读起来是否"先略感意外、再觉得正好"？最后一句是否具体、贴切、让读者带走一个画面或一句话？能不能在"该停的地方"停下？
- **可用结尾**：回环（回到开头的意象/问题，但有了新的理解）；一句准确的引语；一个具体的后果/画面；把前文的证据收束成一句短的、具体的结论。Zinsser 说："what usually works best is a quotation."（S4）
- **不要用的结尾**：「下次看到……不妨……」「希望大家……」「我们应该……」「让我们一起……」；总结全文（"综上所述"）；文章没有回答的反问；与正文无关的升华/鸡汤。平台明确把"强行升华/反思"列为低质 AI 写法（S15b）；项目旧规范把"结尾派活"判为上一轮的错误（I1）。
- **最后一句的力度来自具体和贴切，不来自大词**。Strunk 的句末强调原则（S3）可以借用到结尾：把最想让人记住的东西放在最后，但那个东西必须是具体的、由前文长出来的。
- **检验**：最后一段有没有引入新事实？有，说明它应该往前放。最后一段有没有告诉读者"应该怎么想/怎么做"？有，先把指令删掉，看看事实本身能推出什么。

### 3.7 标题：具体、有张力、题文相符

**先说证据边界**：标题的外部一手证据主要是平台规则（S15）；我没有找到高质量因果研究证明某类中文标题能提高今日头条 CTR。项目内部的标题数据（I4）也很小（n=10–22，受账号权重/展现量共线影响）。所以下面分两层：平台硬规则（外部、必须遵守）与项目自己的假设（内部、待验证）。

**必须遵守（平台 / 项目格式）**：

- 长度 2–30 字（I4 的 H1；平台硬限制）。
- 不用「震惊/揭秘/重磅/突发」等标题党词（I4 的禁用词表；S15d 的标题治理公告）。
- 题文相符：标题承诺的问题，正文必须回答；标题里的数字/结论，正文必须有依据（S15a、S15e）。
- 不低俗、不夸大、不猎奇、不误导（S15d）。
- 标题不做「正文只是把标题展开一遍」的事：官方把「标题与正文内容高度相似且内容质量差」列为低成本低质创作（S15c）。

**质量建议（基于工艺原则，不是 CTR 承诺）**：

- 标题要有一个具体对象（人/岗位/公司/产品/研究样本）和一个张力（变化、代价、反差、问题）。不要只报话题：「AI 与代码评审」是话题；「AI 写代码更多了，交付为什么没跟上」是张力。
- 标题是文章的第一句：要抓住读者，也要给出"凭什么读"（S4）。但不能靠夸张——否则正文兑现不了，就是标题党（S15a、S15d）。
- **不要复述来源标题**：如果来源已经说「瓶颈转到评审」，你的标题需要带出本文的新东西：机制、样本、数据、边界或对读者的含义。没有新东西，就不要写这一篇。
- **不要为凑数加数字**（I4：有数字一项在 n=10/11 的实测里没有正向效果；S15c 把无意义数字盘点列为低质）。数字只有在它承担张力、且正文有解释时才用。
- **问题型标题必须用数字结账**：如果标题问「为什么没变快」，正文必须拿出对应的数字/机制来回答，不能用类比或另一个反问交差（I7；S15a 的"货不对板"）。
- **项目旧的「主语必须是人」**（I2）是内部 CTR 假设，不是平台规则。它可能漏掉以「655 家公司」「一份工作论文」为主语的好标题；建议用「具体对象」代替「必须是人」，并把「人」作为加分项。是否保留，用项目自己的数据检验。

**示例（同一篇，标题各有取舍）**：

- 差（复述来源、无读者处境）：「AI写代码变快了，瓶颈挪到了代码评审」。
- 好（具体样本 + 张力 + 正文能兑现）：「655 家公司用了 AI 编程代理：代码更多，交付没跟上」（含空格 28 字符，符合 30 字上限）。
- 好（具体数字 + 问题，正文必须回答）：「AI 写的代码多了三成，为什么交付没跟上」（含空格约 20 字符）。
- 注意：数字必须与所引论文的版本一致；论文版本、样本变化时，标题里的数字也要跟着改。

### 3.8 语言与「去 AI 味」

**原则**（S1、S4、S5、S7、S11、S14）：用日常词、主动语态、具体动词；删掉套话、副词堆叠、空转的名词化；读出声。鲁迅的「白描」是这四个字："有真意，去粉饰，少做作，勿卖弄。"

**中文里的对应操作（本报告的本地化，不是原典逐字）**：

- 动词优先：「对代码进行评审」→「评审代码」；「实现了效率的提升」→「快了 8 分钟 / 少改 3 轮」（有数据才写）；「具有一定的代表性」→「能代表一部分……」或删掉。
- 删掉清嗓子：「在……的背景下」「随着……的发展」「不难发现」「值得注意的是」「从某种意义上说」「众所周知」「某种程度上」——删掉后如果意思没变，就删。
- 少用副词和形容词：「极大地」「显著地」「彻底」「完美」「深刻」；用事实、数字和动作替代。King 说副词是"the timid writer"的工具（S5）。
- 少用大词/黑话：「赋能、抓手、闭环、颗粒度、生态位、底层逻辑」；如果日常词能说清，就用日常词（S1 的第五条；S14 的 "language of everyday speech"）。
- 避免无出处的「不是 X，是 Y」：先写出 X 的出处；写不出，就别用这个句式（S1；内部 I3）。
- 避免对称金句和每段收束的格言：文章由论证推动，不是由 7 句金句推动（S14；内部 I1 的节奏观测）。
- 不要用「AI 味」的词表来伪装人味：真正去 AI 味的是**具体的材料、真实的判断、准确的动作**，不是加几个「说白了」「讲真」。平台把「机器仿人」「套路化模板」列为低质（S15b）。

**读出声与陌生人测试**（S7、S8）：写完后读一遍；读起来不像你对朋友说话的句子改掉。再假装是陌生人，只读纸面，问自己：它是否完整、是否准确、是否有一个地方含糊其辞。

### 3.9 从材料到成稿的流程

1. **收集 3–5 个硬事实**：每个带出处、样本、限制；至少一个一手来源。
2. **读一手材料**：摘要、方法、结果、限制；把限制抄进来源卡。
3. **写「判断卡」**：真实反方、判断、理由、证据、反证条件、现场/锚点、新增量。
4. **选开头类型**：硬事实异常组合 / 真实场景 / 真实引语 / 会回答的问题。
5. **快写初稿**：按 §3.5 的骨架写，段落不押韵、不预先抛光。
6. **事实校对 + 陌生人测试 + 删减 + 朗读**：四遍分开做。
7. **最后写标题**：写完正文再写标题；检查题文相符、长度、是否复述来源。
8. **交付自检**：把「判断 / 反证条件 / 最强反方 / 3 个可核锚点」写进交付说明；缺一项就退回。

依据：S4、S6、S7、S8、S9、S10、S13、S14、S15。

### 示范：用同一篇论文的材料重写几个片段

> 这不是要发布的成稿，只示范写法；只用 S17 中可核的事实。正式成稿前要重新核对论文版本，并写明工作论文、专有数据等限制。

**开头（第一段 + 第二段）**：

> 用了 AI 编程助手，代码多了三成，交付却没跟上。
>
> 哈佛大学的 Fiona Chen 和 James Stratton 在 2026 年 11 月版的工作论文里，统计了 655 家公司、720,542 名员工的工作数据。采用助手 12 个月后，代码行数增加 30.4%，提交增加 16.8%，PR 增加 20.9%；最终交付的软件产出只有很小的变化。两位作者把原因指向评审：代码在评审前等得更久、在评审中停留更久、被要求修改更多。

**中段（机制 + 限制 + 反方）**：

> 把评审拆开看，论文衡量的是三段流程：PR 打开到第一次有人评论、第一次评论到合并、每个 PR 收到多少条意见。摘要说代码在评审前等得更久、在评审中停留更久、被要求修改更多——评审不是一句「心算」能概括的，它有等待、有阅读、有返工。
>
> 这不是「所有公司都变慢」的定律。论文的数据来自工程分析平台 Jellyfish 的客户公司，样本 655 家；作者标注它是 Job Market Paper，数据合作方只检查了是否泄露商业信息，"it was not reviewed for its scientific content"。它说的是这批公司在这段时间里的情况；如果企业随后扩充评审能力，或者把评审前移，结论可能减弱。

**结尾**：

> Chen 和 Stratton 在摘要里的结论很克制："Code review becomes the bottleneck." 代码写得更多了，交付没有按同样的幅度跟上来；多出来的代码停在评审前，等着有人看。

（对照原开头：「主流说AI让写代码变快了；我不同意——它只是把堵点从『写』挪到了『看』。」——同一主题，原稿没有一个人、没有一个研究数字、没有一处限制；示范里的每个事实都可回到 S17。）

## 4. 应避免的写法（负面清单）

| # | 不要写 | 改成 | 依据 |
|---|---|---|---|
| 1 | 「主流说 X；我不同意」没有持有者、没有「因为」 | 点名真实的人/机构/文章 + 出处；写出「我认为 Y，因为 Z」 | S6、S9、S2、I2 |
| 2 | 「哈佛研究者/有研究说」不写作者、论文、样本 | 作者、机构、论文名、版本日期、样本、方法、限制 | S13、S15a、S17 |
| 3 | 用 HN 分数/阅读量/点赞证明观点 | 热度最多作钩子；论证用一手数据 | S12、S6 |
| 4 | 用死喻/格言代替机制（「心算」「账单结构」「全价」） | 写出 A→B→C；比喻只是辅助 | S1、S14 |
| 5 | 没有测度的顺口断言（「bug 少了」等） | 找到对应测量；找不到就删，或标明是推断 | S13、S15e、S3 |
| 6 | 零人物、零场景、零细节 | 一个真实的人+动作+物、文件细节或过程现场 | S16、S4、S3 |
| 7 | 编造经历、引语、人物、场景 | 用公开材料/第二人称工作现场；推断标明是推断 | S13、S17、I1 |
| 8 | 七段并列金句；一段一句结论 | 一段一个功能、段段推进；做删段测试 | S14、S4、S3、S10 |
| 9 | 开头铺背景、下定义、寒暄 | 直接进入事情；事实随故事给出 | S14、S4 |
| 10 | 结尾派活、升华、反问、总结全文 | 停在具体画面/引语/后果/回环；该停就停 | S4、S15b、I1 |
| 11 | 标题复述来源、标题党、题文不符 | 具体对象 + 张力 + 正文能兑现；≤30 字 | S15a、S15c、S15d、I4 |
| 12 | 副词/形容词堆叠、被动、名词化、套话 | 具体动词 + 主动语态 + 日常词；删空转成分 | S1、S5、S4、S14、S11 |
| 13 | 无来源的「不是 X，是 Y」/对称金句 | X 必须具体、有出处；写不出就别用 | S1、I3 |
| 14 | 为凑字数把速写拉成长文 | 补一手材料/反方/现场；补不到就换选题或缩题 | S10、S15c |

## 5. 可直接写进 AI 写作 prompt 的规则块

以下规则块是本报告对 §2–§4 的综合，不是任何单一来源的原话；每条原则的出处见前文。

### 5.1 判断卡（建议作为写作 brief 的必填 JSON）

```json
{
  "counter_position": {
    "holder": "真实的人/机构/文章；不能是'主流'",
    "claim": "对方最强版本的观点",
    "source": "链接/篇名/日期"
  },
  "judgment": "一句话；含对象、范围、时间；不是'我不同意'",
  "reason": "A→B→C 的机制，不用比喻代替",
  "evidence": [
    {
      "source": "作者/机构/标题/日期/版本",
      "detail": "样本、数字、文件细节；含单位",
      "supports": "它支持哪一句",
      "does_not_support": "它不能支持哪一句",
      "limitation": "样本/时间/利益/是否同行评审"
    }
  ],
  "falsifier": "如果观察到什么，这个判断就错了",
  "anchors": ["真实的人+动作+物 / 文件细节 / 读者工作现场"],
  "novelty": "相对来源新增的机制/边界/含义/预测/反例",
  "strongest_objection": "最强反方 + 回应"
}
```

### 5.2 System prompt（可直接粘贴）

```text
你要写一篇 800–1500 字的中文评论长文，发布在今日头条。读者是正在为工作和收入发愁的普通人，不是行业分析师。

【动笔前】
先填写判断卡。以下任一字段缺失，不要写正文，只返回缺失项：
1. 真实的反方：谁（具名的人/机构/文章）在什么场合说了什么？给出处。不能写"主流""很多人""有观点认为"。
2. 判断：一句话，含对象、范围、时间。不能只是"我不同意"；必须是"我认为……因为……"。
3. 理由：A→B→C 的机制。不能用比喻代替原因。
4. 证据：至少一个一手来源（论文/官方文件/原始数据）；正文第一次出现时写清作者/机构/标题/日期/版本/样本；注明它支持哪一句、不支持哪一句。互动数据、阅读量、点赞不能当证据。
5. 反证条件：如果看到什么，这个判断就错了？
6. 现场：至少一个真实的人+动作+物、文件细节或过程细节；不能编造人物、引语、经历。
7. 新增量：相对来源，你的判断新增了什么（机制/边界/含义/预测/反例）？只是复述来源标题就重写。

【正文】
- 开头：直接进入事情。前两段出现具体锚点（人名/机构/数字/文件/动作/真实引语或你会回答的问题）。不写"随着……""在当今……""主流说……"，不做背景铺陈。
- 结构：有开头、中段、结尾。每段只做一件事，并且推进；删掉任一段，文章会受损。不要写成"一段一句金句"的连续体。至少一段处理最强反方或材料限制。
- 场景/细节：只写有意义的细节——删掉它，读者对判断的理解会变。展示之后，再解释意义。
- 语言：主动语态、具体动词、日常词。删掉套话、副词堆叠、空转的名词化。不用没有出处的"不是 X，是 Y"，不用对称金句和黑话。
- 结尾：停在该停的地方。用具体画面、准确引语、回环或后果收束。不写"下次/不妨/希望/我们应该/让我们一起"，不总结全文，不用未回答的反问，不升华。
- 长度：800–1500 个汉字；不靠格言、重复、形容词灌水。

【标题】
- ≤30 字；题文相符；有具体对象和张力；不标题党、不夸大、不误导；不复述来源标题。
- 问题型标题必须用正文的数字/事实回答；不要为凑数加数字。
- 标题承诺的内容，正文必须全部兑现。

【交付前自检】
在正文后列出：判断 / 反证条件 / 最强反方 / 3 个可核锚点 / 每个事实断言的出处。任何一项缺失，先补再交。

【禁止】
- 编造人物、引语、经历、数据、场景。
- 把二手报道或论坛热度当一手证据。
- 用"主流说""有研究说""哈佛研究者"这种无名字的权威。
- 标题与正文高度相似、无意义数字盘点、强行升华/反思、小事扩写、无效展开。
```

## 6. 来源清单与核验状态

以下链接与页面均在 2026-12-17 访问/核对；S17 的版本按论文 PDF 自身标注。

### 外部来源

- **S1** George Orwell, "Politics and the English Language" (1946), The Orwell Foundation. https://www.orwellfoundation.com/the-orwell-foundation/orwell/essays-and-other-works/politics-and-the-english-language/
- **S2** George Orwell, "Why I Write" (1946), The Orwell Foundation. https://www.orwellfoundation.com/the-orwell-foundation/orwell/essays-and-other-works/why-i-write/
- **S3** William Strunk Jr., *The Elements of Style* (1918), Project Gutenberg eBook #37134. https://www.gutenberg.org/files/37134/37134-h/37134-h.htm
- **S4** William Zinsser, *On Writing Well*（第 6 版，2001；另用 1980 年版 "Simplicity" 授权转载）. "Simplicity" 摘录：https://websites.umass.edu/wwclement/simplicity/ ；用于核对全文的 PDF：https://dn790000.ca.archive.org/0/items/OnWritingWell/on-writing-well.pdf （该 PDF 为可访问的全文副本，非出版社官方页面）。
- **S5** Stephen King, *On Writing: A Memoir of the Craft* (Scribner, 2000). 引文核对自全文 PDF 副本：https://dn720006.ca.archive.org/0/items/english-collections-k-z/On%20Writing_%20A%20Memoir%20of%20the%20Craft%20-%20Stephen%20King.pdf ；“adverb”在 "Toolbox" 章，“kill your darlings”在 "Pacing" 章。
- **S6** Paul Graham, "How to Write Usefully" (2020). https://paulgraham.com/useful.html
- **S7** Paul Graham, "Write Like You Talk" (2015). https://paulgraham.com/talk.html
- **S8** Paul Graham, "Putting Ideas into Words" (2022). https://paulgraham.com/words.html
- **S9** Paul Graham, "The Age of the Essay" (2004). https://paulgraham.com/essay.html
- **S10** 鲁迅《答北斗杂志社问》（1931），中文马克思主义文库《鲁迅全集》电子版. https://www.marxists.org/chinese/reference-books/luxun/13/013.htm
- **S11** 鲁迅《作文秘诀》（1933），同上. https://www.marxists.org/chinese/reference-books/luxun/14/050.htm
- **S12** Karl Popper, "Science as Falsification"（《Conjectures and Refutations》1963 节选），Bowdoin 课程页. https://tildesites.bowdoin.edu/~j.knockel/falsification/
- **S13** The Associated Press, "News Values and Principles: Telling the Story". https://www.ap.org/about/news-values-and-principles/telling-the-story/
- **S14** The Economist, *Style Guide*（第 12 版；版权页列至 2018；Profile Books）. PDF：https://www.economist.com/sites/default/files/pdfs/style_guide_12.pdf
- **S15a** 今日头条《头条创作"四要四不要"，共同守护创作秩序》（2023-11-29，创作者小助手）. https://www.toutiao.com/article/7306857769092366863/
- **S15b** 今日头条《今日头条关于滥用AI手段生成低质内容的治理公告（一）》（2024-11-28，头条号）. https://www.toutiao.com/article/7442290390092268042/
- **S15c** 今日头条《创作者小课堂-避免"预制菜式"批量生产低成本内容》（2025-07-04，头条号）. https://www.toutiao.com/article/7523053028627218984/
- **S15d** 今日头条《今日头条关于封面和标题博眼球内容的治理公告》（2025-05-21，头条号）. https://www.toutiao.com/article/7506805798228509219/
- **S15e** 今日头条《今日头条低质账号专项治理公告（1月）》（2026-02-13，头条号）. https://www.toutiao.com/article/7606223102510383656/
- **S16** Quote Investigator, "Quote Origin: Don't Tell Me the Moon Is Shining; Show Me the Glint of Light on Broken Glass" (2013; updated 2024). https://quoteinvestigator.com/2013/07/30/moon-glint/ 其引用的原始出处为 Chekhov 1886 年 5 月致兄长 Alexander 的信，英译见 *The Unknown Chekhov* (1954, trans. Avrahm Yarmolinsky), p. 14.
- **S17** Fiona Chen & James Stratton, "Artificial Intelligence in the Firm: Bottlenecks in Software Production", Job Market Paper, current version 2026-12-16（first 2026-01-07）. https://fion.ac/jellyfish.pdf （SSRN 摘要页：https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7765398；本次未能访问 SSRN，使用作者 PDF）

### 内部上下文（不是外部证据）

- **I1** `archive/docs/CRAFT.md`（旧写作规范：在场帧、让判断从场面里长出来、结尾留余味、不派活等）
- **I2** `docs/adr/0097-topic-sharpness-two-criteria-inner-claim-outer-subject.md`（反方 / 分歧 / 理由；主语测试）
- **I3** `docs/adr/0082-prose-rules-as-tags-not-gates.md`（38 处「不是 X，是 Y」、0 处来源；结尾模板的复制；不把文笔做成硬门）
- **I4** `platforms/title-rules.md`（标题 2–30 字、禁用词、n=10/11 的实测）
- **I5** `growth/data/research-2026-12-16.md`（原稿的选题判断，与稿件首句一致）
- **I6** `outputs/2026-12-16-ai-coding-review-bottleneck.md`（被诊断的原稿）
- **I7** `archive/growth/RULES.md`（旧的正文格式规格：首段 ≤38 字、全文 ≤1500 字、内部词汇等）

### 未能验证 / 未采用

- **complexdiscovery 原文**：直接访问返回 403，未能读到正文。Hacker News 帖子本身已通过 HN Algolia API 核对（item 50538303：334 分 / 471 评论：2026-11-17）；原稿引用的博客如何转述论文，未能逐字验证。
- **关于论文的二手数字**：例如 David Fabian 的解读（"More code, same output: the review gap"，2026-10-12，https://www.davidhfabian.com/revision-cuello-de-botella-ia ）使用 718 家公司 / 约 72.6 万人 / 数据到 2026 年 3 月，与当前 PDF（655 家 / 720,542 人 / 2021-01 至 2026-08）不同。我以当前版 PDF 为准；这也说明引用二手数字有版本风险。
- **今日头条完整《社区规范/内容创作规范》**：`baike.toutiao.com` 的页面只返回标题/目录，正文被截断，未能读取全文；本报告使用的是头条号/创作者小助手公开发布的 5 篇官方公告与课堂文章（S15a–e）。
- **《华尔街日报是如何讲故事的》/ William E. Blundell 的 *The Art and Craft of Feature Writing***：未读到全文（archive.org 访问超时/受限），故未引用其原句。
- **Poynter 的结尾/结构文章**：访问返回 403，未使用；Zinsser 的 "The Lead and the Ending" 覆盖了相近工艺原则。
- **福楼拜 / 司汤达的编辑原则**：没有追溯到可靠的一手文本，未采用。
- **Chekhov 的「show me the moon」短句**：经 Quote Investigator 考证是后来的压缩改写；本报告只引用 1886 年原信的英译，并且未直接核对 1954 年原书，仅通过 QI 的引用核对。
- **没有找到的因果证据**：没有任何高质量研究证明本文的写作规则能提高今日头条的 CTR；项目内部也只有小样本、非随机的数据。本报告不把「质量」写成「流量保证」。
- **没有找到的官方定义**：今日头条公告没有给出「文学质量」的定义；它们的「优质」是内容治理语境下的标准（信源、题文相符、真实、有新知、非模板化）。本报告的文学/工艺标准来自 S1–S14，不能反过来冒充平台规则。

## 7. 一页检查清单

**判断（写前；任何一项不过，不写）**

- [ ] 能填出「真实的反方 + 出处」；不是「主流/大家/有研究说」。
- [ ] 判断有对象、范围/时间；不是「我不同意」，而是「我认为……因为……」。
- [ ] 相对来源有新增：机制 / 边界 / 含义 / 预测 / 反例，至少一个。
- [ ] 写出了反证条件：「如果观察到 ___，这个判断就错了」；写不出就不算可被反驳。
- [ ] 动手前会写「假设卡」，但允许研究后修改判断；不允许没有判断。

**证据（不核实不写）**

- [ ] 至少 1 个一手来源：作者/机构/标题/日期/版本/链接；论文读到样本、方法、结果、限制。
- [ ] 每个数字有单位、样本、时间、出处；互动/热度不在证据栏。
- [ ] 至少一个最强反方 + 回应；至少一条材料限制或反例写进正文。
- [ ] 每个事实性断言可追溯；推断标明是推断；没有编造人物、引语、经历。
- [ ] 顺口的断言（如「上线前发现的 bug 少了」）已找到对应测量，或删除/降级为推断。

**开头 / 现场 / 结构**

- [ ] 前两段有具体锚点（人名/机构/数字/文件/动作/真实引语/会回答的问题），不是背景铺陈。
- [ ] 至少一帧「人+动作+物」或真实过程/文件细节；删掉它，读者对判断的理解会变。
- [ ] 每段只做一件事且推进；删掉任意一段，文章会受损；否则删/并。
- [ ] 不是「一段一句金句」的连续体；长段给证据/机制，短段给转折。
- [ ] 开头没有「随着/在当今/主流说」；结尾没有「下次/不妨/希望/让我们一起」或未回答的反问。
- [ ] 结尾停在具体画面/引语/后果/回环；最后一句具体、贴切，不是最空泛的升华。

**语言 / 标题 / 底线**

- [ ] 朗读一遍：套话、副词、空转的名词化、无来源的「不是 X，是 Y」已删。
- [ ] 标题 ≤30 字、题文相符、有具体对象/张力、不复述来源标题、不标题党；问题型标题正文用数字/事实回答。
- [ ] 字数 800–1500（汉字）；不是靠格言、重复、形容词灌水。
- [ ] 平台低质特征自检：标题与正文高度相似、无意义数字盘点、强行升华/反思、小事扩写、无效展开、编造/夸张——均未出现。
- [ ] 交付时附带：判断 / 反证条件 / 最强反方 / 3 个可核锚点 / 事实断言与出处；缺任何一项退回。

**如果只记三条**：真实且可反驳的判断（相对来源有新增）× 一手可核的证据 + 至少一个具体现场 × 段段推进、结尾不训人、标题不骗人。
