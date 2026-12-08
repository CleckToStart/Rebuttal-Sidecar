# Rebuttal Sidecar Agent Skills（中文阅读版）

> [!NOTE]
> 本目录（`docs/skills-zh/`）为 **Rebuttal Sidecar 科研全生命周期 7 件套技能的简体中文阅读版**，**仅供用户自行阅读与参考**，**不会打包进软件安装包（`.exe`），也不会被 `npx skills` 导入**。
> 供 AI Agent 运行加载的标准英文 Skill 原文位于 [`skills/`](../../skills/README.md)。

---

## 全流程 7 件套技能导航

| 阶段 | 中文阅读版 | 英文运行版（`skills/`） | 核心定位与要点 |
| :--- | :--- | :--- | :--- |
| **0. 文档底座** | [`research-docs-workflow`](research-docs-workflow.md) | [`SKILL.md`](../../skills/research-docs-workflow/SKILL.md) | `docs/` 三文档（`master_design.md` / `claims_ledger.md` / `todo.md`）、分期刊扁平化稿件隔离、`latex_templates/` 与 `.pptx` 屏蔽、独立 `docs:` Commit |
| **1. 选题与直觉** | [`research-idea-and-intuition`](research-idea-and-intuition.md) | [`SKILL.md`](../../skills/research-idea-and-intuition/SKILL.md) | 苏格拉底式问题收敛、五维价值框（Higher / Faster / Stronger / Cheaper / Broader）、MECE 与审稿前 3 分钟测试、概念评审门禁与人类科研品味把关 |
| **2. 文献与证据** | [`literature-and-evidence`](literature-and-evidence.md) | [`SKILL.md`](../../skills/literature-and-evidence/SKILL.md) | 按机制聚类的对比矩阵、带日期的预印本/竞品追踪、显式研究筛选边界（Study Screening）与零幻觉 BibTeX 核验 |
| **3. 实验与台账** | [`experiment-and-ledger`](experiment-and-ledger.md) | [`SKILL.md`](../../skills/experiment-and-ledger/SKILL.md) | 锚定 `claims_ledger.md` 的对照与消融协议、`Proposed / Executed / Verified` 状态隔离、`datas/README.md` 数据溯源与每轮结论闭环 |
| **4. 写作与人味化** | [`academic-paper-writing`](academic-paper-writing.md) | [`SKILL.md`](../../skills/academic-paper-writing/SKILL.md) | 4 拍摘要、漏斗/七要素引言、证据前置结果叙事、分章节术语预算与去黑话规则、去 AI 味、正文自洽与正附录强一致规范 |
| **5. 审稿与完整性** | [`paper-review-and-integrity`](paper-review-and-integrity.md) | [`SKILL.md`](../../skills/paper-review-and-integrity/SKILL.md) | 双轨预审（P0 仅正文人类代理 + P1 全文技术审校以消解附录偏置）、多端数值与公式跨审、引用审计、双盲合规与投稿门禁 |
| **6. 返修与转投** | [`paper-rebuttal-workflow`](paper-rebuttal-workflow.md) | [`SKILL.md`](../../skills/paper-rebuttal-workflow/SKILL.md) | 审稿意见原子拆解（`R1-C1`）、`[Main]` vs `[Appendix]` 先修后收拢策略、基于实证的返修承诺、`latexdiff` 修改块双向绑定与转投迁移 |
