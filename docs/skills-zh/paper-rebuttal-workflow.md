> 对应英文运行版 Skill：[`skills/paper-rebuttal-workflow/SKILL.md`](../../skills/paper-rebuttal-workflow/SKILL.md)（本中文文档仅供阅读，不打包进软件）

# paper-rebuttal-workflow（审稿意见原子拆解、返修联动与 Rebuttal 闭环）

开展有据可查、从容不迫的同行评审返修循环：把冗长杂乱的审稿意见拆解成原子级待办条目，将每一句回复精准绑定到真实的稿件 Diff 修改块，输出基于实证、语气冷静专业的点对点回复信（或在拒稿后规划干净的转投方案）。

> **语言要求**：所有面向用户的工作产物——审稿意见拆解表、`.rebuttal_todo.json` 的 `summary` 与修改备注、转投规划及 `docs/todo.md` 更新——均必须使用**简体中文**。正式的点对点回复信（`response_draft` / 导出的 Rebuttal 信件）随目标投稿语言（国际会议/期刊用英文，中文期刊用中文）。

## 适用场景

- 收到 Major Revision / Minor Revision 或 Revise-and-Resubmit 审稿意见
- 将多段审稿意见拆解进 `.rebuttal_todo.json`（或 Markdown 返修台账）并标注精确修改位置
- 核验每一句“我们在文中修改了 XXX”是否都在实际 `latexdiff`（`diff.tex`）中落实
- 撰写点对点 Markdown / LaTeX Rebuttal 回复信，或在拒稿后制定无损转投计划

## 标准工作流步骤

### 1. 审稿意见原子拆解与分诊

绝不把包含多个子问题的一整段审稿意见当成单个复选框应付，而是拆分成原子 ID（`R1-C1`、`R1-C2`、`R2-C1`...）：

- 为每条标明**优先级（`Major / Minor / Clarification`）**与**处理动作类型（`补充实验 / 分析与讨论 / 文本澄清 / 纠错修订 / 礼貌划界`）**。
- 在 `.tex` 源码中检索定位，为每条绑定准确的 **`target_location`**（如 `Section 3.2, Eq. (4)`）。
- 尽早识别不同审稿人之间的冲突意见（例如 R1 要求扩写推导，R2 要求删减篇幅），提前制定平衡折中方案。

### 2. 基于实证的返修原则

- **只承诺能核验做到的事**：绝不在 Rebuttal 回复信里承诺还没跑出来的实验、编造未来指标或画大饼。
- **拒绝防御性抬杠**：对有效批评爽快直面承认，开门见山给出已完成的具体修改或实证结果，并明确标注新位置（章节/公式/行号），让审稿人一眼找到而无需全文翻找。
- **台账同步刷新**：只要返修补实验新增了数据或收窄了结论边界，同步更新 `docs/claims_ledger.md` 与 `docs/todo.md`。

## 应对重附录 / AI 辅助审稿意见（先修后收拢策略 Fix-and-Recenter）

近期审稿意见中越来越常见由大模型从附录深处挖出的大量细碎挑刺（符号口径不一致、次要表格缺显著性检验或边缘混杂因素提问）。推荐采用 **Fix-and-Recenter（快修重锚）** 策略应对：

1. **按作用范围打标分类**：
   - 将每条意见标记为 **`Core-Contribution`（`[Main]` — 涉及正文立意、核心方法或主结论）** 或 **`Appendix-Detail`（`[Appendix]` — 涉及补充表格、深处证明或次要统计检验）**。
2. **快速修补消除“粗糙感”**：
   - 对于命中真问题的 `Appendix-Detail` 意见（如正文符号与附录硬编码数字不一致、次要表缺少种子方差或设置说明不清），在修订稿中干脆利落地修好，回复时简明致谢并写清已修正，不需过度卑微反复道歉。
3. **把叙事拉回主贡献**：
   - 防止整个 Rebuttal 被几十条周边补实验拖偏主线；回应完具体的附录细节后，明确把结论收拢回正文核心贡献与主要科学发现为何依然稳固成立。

### 3. 修改块双向绑定与可追溯审计

封板导出任何返修包前，完成**修改正文**与**回复承诺**之间的双向核对：

- **零悬空承诺**：每条标为已修改的 Todo 都必须绑定具体改动依据（接入工具时绑定 `latexdiff` Hunk ID `H1, H2, ...`，独立使用时附明确的前后修改摘要）。
- **零静默大改**：新版稿件里每一块实质性的大段改动，都应能追溯回至少一条审稿意见 Todo（或作者显式记录的主动润色），避免出现审稿人看不懂的无主大改。
- 核对返修新增数字不与 `datas/README.md` 及 `docs/claims_ledger.md` 冲突。

### 4. 点对点回复信与拒稿转投

- **回复信（Markdown & LaTeX）**：按审稿人结构化分组，先摘录简洁问题要点，再陈述具体修改动作并附带精准章节/修改块索引，并对 LaTeX 特殊字符（`_`、`%`、`&`、`#`、`$`）做好安全转义。
- **拒稿转投迁移**：在 `docs/manuscripts/<NewJournal>_manuscript/` 新建独立投稿目录（或 `<Journal>_manuscript_r2/`），保留旧版 Git Tag / `_archive/` 归档不变，并将上轮未解决的审稿硬伤直接带入新版核查清单，避免带着已知缺陷重投。

## 可选 Rebuttal-Sidecar MCP 加速

本技能通过 `.rebuttal_todo.json`、`git diff` / `latexdiff` 与 Markdown/LaTeX 文件即可 **100% 独立使用**；连接 `rebuttal-sidecar` MCP 后可触发桌面端完整闭环联动：

1. 调用 `list_paper_manuscripts` 与 `list_review_todos(include_hunks=true)` 读取全局状态与 Diff 块。
2. 调用 `upsert_review_todo` / `delete_review_todo` 写入拆解条目，并在摘要与备注中清晰标注 `[Main]` 或 `[Appendix]`。
3. **修改 `.tex` 后自动关联多处 Diff 修改块**：单条意见修订可调用 `link_review_diff_hunks(refresh_diff=true, todo_id="R1-C1", auto_link_orphans=true, status="agent_done")`，批量多条修改传入 `links=[...]`，将所有改动区间（`H1, H2, ...`）与对应审稿意见精准绑定。
4. 调用 `trigger_latex_compile` 在沙盒内重建 Diff PDF、Clean PDF 以及带 `[R1-C1]` 边注批注的对比稿。
5. 调用 `export_rebuttal_letter(include_diff_refs=true)` 一键导出带精准 Diff 锚点的点对点回复信，并用 `save_research_doc` 同步更新三文档状态。
