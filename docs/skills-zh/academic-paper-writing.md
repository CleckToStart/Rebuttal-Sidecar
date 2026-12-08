> 对应英文运行版 Skill：[`skills/academic-paper-writing/SKILL.md`](../../skills/academic-paper-writing/SKILL.md)（本中文文档仅供阅读，不打包进软件）

# academic-paper-writing（顶会/顶刊论文写作、去黑话、去 AI 味与正附录一致规范）

以 `docs/master_design.md` 和 `docs/claims_ledger.md` 中已核验条目为唯一依据，撰写并打磨简洁耐审、直击要害的学术写作文本，同时系统性清除 AI 腔套话、过量内部黑话与空洞拔高。

> **范围说明**：严格专注于稿件宏观结构、行文质感、LaTeX 分节起草及投稿附属文件撰写；**不包含**绘制图表或数据可视化。
>
> **语言要求（简体中文）**：所有面向用户的文档（`docs/master_design.md`、`docs/claims_ledger.md`、`docs/todo.md`、`datas/README.md`、写作提纲备忘与向用户汇报的修改摘要）**均须使用简体中文**；仅目标英文期刊/会议的 LaTeX 论文（`main.tex`）及正式英文投稿附属文件（`highlights.tex`、`cover_letter.tex`）使用英文。

## 适用场景

- 直接基于 `master_design.md` 和 `claims_ledger.md` 起草完整章节或带 `[PENDING]` 占位的首版初稿
- 润色、重写或压页数（精简 Abstract、Introduction、Method、Results 与 Discussion）
- 降低术语黑话密度、替换泄露的内部实验代号与基准行话、拆解高压缩长定语名词串
- 消除机器翻译感、AI 高频套话、过度防御性垫话与虚弱过渡（“论文人性化 / 去防御性”）
- 撰写投稿附属文档（`title_page.tex`、`highlights.tex`、`cover_letter.tex`）

## 宏观结构蓝图

### 1. Abstract（四拍紧凑预算）

对于 8 页会议论文建议控制在 ~200 词左右，保证每一句话都承载实质信息：

1. **Context（背景）**：1 句话清晰确立高价值研究问题。
2. **Gap（缺口）**：精准点出前人方案始终未能跨越的具体瓶颈。
3. **Method & Core Quantitative Advance（方法与核心量化收益）**：用已核验的核心指标说明*做了什么*以及*提升了多少*（避免在摘要塞入原始分子分母分数或次要基线）。
4. **Significance（意义）**：不带夸张修辞地说明该突破解锁了何种新能力或设计原则。

### 2. Introduction（沙漏型 / 七要素严密逻辑链）

严禁以“近年来深度学习发展迅速”起手，按以下七步构建无懈可击的逻辑链：

1. **为何重要（Why it matters）**：紧扣目标问题的广泛现实或科学意义。
2. **主流范式（Existing paradigm）**：当前主流方案是如何工作的。
3. **具体瓶颈（Concrete bottleneck）**：这些方案在经验或理论上的具体失效表现。
4. **结构性根因（Root cause）**：*为什么*在当前前提假设下，这一失败在结构上几乎不可避免。
5. **核心洞察（Core insight）**：打破该瓶颈的单一核心结构思路。
6. **方法设计（Method design）**：你的机制如何干净地落地这一洞察。
7. **锐利的 MECE 贡献列表（Contributions）**：与 `docs/claims_ledger.md` 严格对齐。条款应偏重**概念层面的总结**（我们诊断了什么问题 / 构建了什么机制 / 证明了什么性质），避免把正文中已经讲过的百分比数字再照抄复读一遍。

### 3. Results（证据前置叙事）

- **每段先抛出科学问题**：每一段 Results 开头先点明*本段检验什么科学问题/假说*，随后给出对照数据、精确数字与前提条件。
- **抑制括号数据轰炸**：正文每句尽量只保留 **1–2 个核心数字**；诸如 `78/87`、`188/199` 这类原始分数、逐子集明细与次要控制组统一卸载到表格中。
- **严格可溯源**：正文里出现的每一个量化数字都必须能在 `docs/claims_ledger.md` 找到已核验对应行（实验尚未完成则保留 `[PENDING]`，绝不杜撰）。

### 4. Related Work、图注与 Discussion

- **Related Work**：重在对比前提假设与机制边界（如免训练 vs 微调、黑盒 vs 白盒、离线 vs 推理期），不要重复抄写 Results 里的实验数字。
- **图注（Figure Captions）**：正文图注保持精炼（通常 2–3 行），直接告诉读者*从这张图该读出什么核心结论*，而非把图里已画出的每根柱子或图例文字再复述一遍。
- **Discussion & Limitations**：明确区分“已观测结果”与“外推启示”；把真实适用边界和失效条件作为客观边界事实直接陈述，无需用卑微道歉的口吻自贬。

## 微观行文人性化与反 AI 味护栏

1. **直接推进因果论证**：用实质技术论点与因果逻辑串联句子；堆砌 *Furthermore*、*Moreover* 这类连接词补不了缺失的推理跨度。
2. **清除防御性垫话**：删除毫无信息量的开场白（*It is worth noting that*、*Importantly*、*As can be clearly seen*）、预设审稿人杠点的讨好式道歉，以及不解释验证了什么性质的空标签（如光喊 *verifiable framework*）。
3. **禁用 AI 味词汇与懒惰破折号**：剔除浮夸套词——*innovative, groundbreaking, paradigm-shifting, transformative, delve, tapestry, testament, seamlessly, leverage（作泛化动词）, unlock the full potential*——同时避免滥用长破折号（`—`）代替严谨逻辑衔接。
4. **精准校准确定性**：既不用绝对夸张词（*proves conclusively forever*），也不用多层虚弱套叠（*tends to possibly suggest that it might*），改用贴合证据强度的动词（*demonstrates under X*、*indicates*、*reduces Y by Z%*）。
5. **不可篡改的事实底线**：所有公式、引用、样本量、单位、实验条件与负面发现必须原样保真。

## 术语分级控制与可读性协议（反黑话漏斗）

不要用一刀切的密集术语写满全篇，而应按**章节功能**分配技术黑话预算，开篇优先保证跨方向可读性，把严格形式化留给定义、方法与证明：

### 1. 分章节术语密度预算
- **Abstract & Introduction（极低密度）**：重点传递直觉、反常识发现与核心结论；杜绝未定义的内部实验代号、评测基准行话和叠床架屋的名词短语。
- **Problem Setup, Method & Theory（高精确度）**：适合正式引入核心术语（如 *total-variation ceiling*、*discordant pairs*、*prefix invariance*、*fixed-sequence Clopper–Pearson*），但在贴上正式标签前先用一句话讲通直觉。
- **Experiments & Analysis（适中密度）**：先讲趋势与现象，不贴流水账式运行日志。
- **Appendix（无限制）**：精确的代码标识符、Manifest 文件名、CLI 参数及完整消融网格均放在这里。

### 2. 五条强制去黑话规则
1. **禁止内部实验标识符泄露进正文**：
   - 将晦涩的内部实验代号（如 `Arm N`、`Arm I`、`(N, I)`、`SWE_L2=1`、`M-DUR`、`*.json` 编号等）在正文中替换为**一眼看懂的语义化命名**（如 *Baseline*、*Freshness-Prompted*、*Same-Prompt*、*Token Cutoff*）。
   - 在附录中专门维护一张“可读名称 -> 代码/日志标识符”的复现映射表；所有英文缩写在正文首次出现时展开全称。
2. **用标准学术英语替换基准代码行话**（尤其适用于摘要、引言与 ICML/NeurIPS/ICLR 等通用机器学习顶会）：
   | 避免（基准 / 代码黑话） | 推荐（规范学术英语） |
   | :--- | :--- |
   | `gold patch` | `ground-truth patch` / `reference patch` |
   | `gold files` | `target modified files` / `ground-truth files` |
   | `gold-verified probes` | `verified issue tests` / `issue-derived reproduction tests` |
   | `rollout`（非严格 RL 语境） | `run` / `trajectory` / `candidate sample` |
   | `witness`（正式定义前） | `targeted differential test script`（若后续需用 *witness*，在 Method 节正式绑定定义） |
3. **拆解长名词堆叠（反“AI 压缩感”）**：
   - 当名词前堆叠 **3 个及以上连续修饰词**（如 *normalized self-consistency short-circuit*、*position-debiased cross-suite repository tests*），改写为更自然的主动动词短语或动名词结构（如 *"Exact-match fast path"*、*"Cross-running repository tests"*）。
4. **首次出现通俗解释门禁**：
   - 在摘要中优先使用简洁直白的大白话替代窄领域黑话（如用 *"one-right/one-wrong pairs"* 替代 *"discordant pairs"*）。
   - 正文正式引入可复用术语时做一次显式绑定：*"...whenever one patch resolves the task and the other fails (a **discordant pair**)..."*。
5. **禁止跨章节数字复制复读**：
   - 不要把同一组百分比在 Abstract → Intro 正文 → Contributions → 图注 → Related Work → Conclusion 里来回粘贴五遍，让每个章节承担各自粒度的信息。

## 附录卫生与正附录强一致规范（Anti-Appendix-Bias Rule）

现代 LLM 审稿人（以及 AI 辅助的人类审稿人）对每一页赋予同等权重，超过 50% 的 Weakness 直接来自附录；而纯粹的人类审稿人又会对“把核心直觉或关键流程藏进附录”的正文给出差评。详细附录对可复现性仍至关重要，应采用以下卫生规范而非删光附录：

1. **正文必须完全自洽可读（面向人类审稿人）**：
   - 核心动机、机制直觉、关键算法与测试流程以及主要结论**必须**在正文中独立讲透，不能强迫读者跳进附录才能理解。
   - 附录严格只承载完整数学证明、穷举式超参数表、辅助消融、复现 ID 映射表以及定性案例分析。
2. **强制执行正附录与跨模态强一致性（面向 AI 与人类审稿人）**：
   - 逐一交叉核对正文与每个附录小节里的所有公式、损失权重、符号记号、数据划分与指标定义。哪怕出现极细微的口径冲突（例如正文公式写作符号权重 `T`，而附录 B 写死成 `1.0`），都会成为自动化审稿直接拒稿的高频靶点。
   - **符号与术语单一含义纪律**：严禁跨章节重载符号（例如不得既用 $p_1, p_2$ 指代候选补丁又用于 $p$ 值；不得用 $p^*$ 同时指代参考真值补丁与算法选中补丁）。散文、表格与架构图内标签须保持术语完全统一（如若把 `Rollout` 改为 `Run`，图框和图注也须同步全改）。
   - **交叉引用检查**：核对 `\ref` / `\Cref` 渲染出来的环境标签类型（`Observation`、`Lemma`、`Proposition`、`Theorem`），防止因共享计数器而张冠李戴。
3. **捍卫附录里的每一组实验**：
   - 严禁把未打磨的草稿表格直接堆进附录；在条件允许时为附录定量表格补齐方差、随机种子或置信区间，或者显式将该小节标注为 *exploratory / illustrative（探索性/示意性）*，避免被当作核心结论来评判。

### 输出定稿前自检清单（4 步）
1. **摘要冷读测试**：非本细分小领域的审稿人通读摘要，是否完全不碰内部代号或数据集字段名就能顺畅读懂？
2. **缩写与代码标识符清扫**：正文首次出现的缩写是否全部展开？文件名、CLI 开关是否全部移入附录？
3. **长名词串扫描**：方法步骤小标题与段落主题句是否使用了主动动词，而非 4 个单词堆出来的名词串？
4. **符号与引用核对**：全篇每一个数学符号是否在散文、公式、表格与图表中具有唯一含义？所有定理/引理引用名称是否与实际环境一致？

## 投稿目录结构与附属文档

所有 `.tex` / `.bib` / `.cls` / `.bst` 源文件扁平保存在 `docs/manuscripts/<JournalAbbr>_manuscript/` 下。若配套撰写期刊投稿附属文件：

- `title_page.tex`：完整标题、作者、单位、通讯邮箱、致谢与 CRediT 贡献声明（用于双盲投稿隔离）。
- `highlights.tex`：3–5 条精炼的 `\item` 亮点摘要，**严格限制每条不超过 85 个字符**。
- `cover_letter.tex`：给主编的简明求职信，概括核心突破、创新点与利益冲突声明。

## 可选 Rebuttal-Sidecar MCP 加速

本技能可直接编辑本地 `.tex` 文件并 **100% 独立使用**；连接 `rebuttal-sidecar` MCP 后可获得额外协同能力：
- 起草前先调用 `read_research_doc`（`key="claims_ledger"` 与 `"master_design"`），定稿前核对附录参数/结果表与 `docs/claims_ledger.md` 及 `datas/README.md` 是否严丝合缝。
- 调用 `list_paper_manuscripts` 查看发现的主稿件 `main.tex` 及 `Title Page`、`Highlights`、`Cover Letter` 状态。
- 调用 `trigger_latex_compile` 触发零污染沙盒洁净/对比 PDF 编译，在不弄乱工作区的前提下捕捉缺失宏包或报错行。
