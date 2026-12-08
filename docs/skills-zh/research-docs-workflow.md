> 对应英文运行版 Skill：[`skills/research-docs-workflow/SKILL.md`](../../skills/research-docs-workflow/SKILL.md)（本中文文档仅供阅读，不打包进软件）

# research-docs-workflow（科研文档底座与多投稿管理规范）

规范 `docs/` 目录下的学术研究文档与多版本投稿管理，将精简的“三文档核心体系”、扁平化 LaTeX 目录结构以及清晰的 Git 历史结合在一起。

## 适用场景

- 初始化新的科研代码仓库，或整理已有项目的 `docs/` 目录结构
- 更新研究设计备忘、实验结论台账或每轮实验后的待办事项
- 准备新的期刊/会议投稿，或在拒稿后迁移至新期刊（转投）
- 为 LaTeX 编译产物、期刊模板及大体积可编辑图表源文件配置 `.gitignore`
- 干净地提交文档更新，杜绝 `*_old.md` / `*_final.md` 冗余备份文件

## 目录结构蓝图

在项目根目录创建如下 `docs/` 结构：

```text
docs/
├── master_design.md               # 主文档: 上层设计 (Why / How / Expected Outcomes)
├── claims_ledger.md               # 台账: 创新点与实验证据映射
├── todo.md                        # 待办: 每轮实验/AI对话后的结论与问题追踪
└── manuscripts/
    ├── latex_templates/           # 期刊官方 LaTeX 模板 (默认 gitignore)
    └── <JournalAbbr>_manuscript/  # 例如 IPM_manuscript/ (每次投稿独立目录)
        ├── main.tex               # 扁平化管理所有 .tex / .bib 源文件
        ├── refs.bib
        ├── figures/               # 导出成品图 (优先矢量 PDF; Word 期刊用 PNG/SVG)
        ├── figure_edit/           # 可编辑源文件 (SVG/PPTX 等, PPTX 不入库)
        └── datas/                 # 论文原始数据与处理后数据 + README.md 说明来源
```

## 标准工作流步骤

### 0. 面向用户文档强制使用简体中文

- **所有面向用户的项目文档必须使用简体中文编写**：`docs/master_design.md`（课题主文档）、`docs/claims_ledger.md`（证据台账）、`docs/todo.md`（待办事项与预算排期）、`datas/README.md`（数据溯源说明）、实验记录、审稿诊断报告与返修拆解计划。
- **仅英文投稿产物使用英文**：目标英文期刊/会议的 LaTeX 正文（`main.tex`）、英文附属投稿文件（`highlights.tex`、`cover_letter.tex`）以及发给英文审稿人的正式点对点 Rebuttal 回复信。

### 1. 维护三文档底座（三文档法）

严格把顶层科研设计文档收敛在 3 个文件以内，避免文档碎片化和叙事漂移，并使用 [`skills/research-docs-workflow/assets/`](../../skills/research-docs-workflow/assets/) 中的标准简体中文模板：

- **课题主文档（`master_design.md`）**：用简体中文记录高层设计，覆盖“为什么做（研究动机与结构性瓶颈）”、“怎么做（核心洞察与方法设计）”以及“预期成果与主线假设（与证据台账故事线一一映射）”。
- **证据台账（`claims_ledger.md`）**：按标准**证据台账**格式撰写：
  - 顶部标明更新日期、核心故事线与强约束声明（*“正文出现的每一个数字必须来自本页”*）。
  - **`## 台账规则`**：1）**强度分级**（`A` = 全量基准/多种子、`B` = 消融/小规模验证、`C` = 辅助背景、`已证` = 形式化定理或证明完备）；2）**零泄露与协议隔离**（严格区分校准集与验证集，解锁后诊断须单独分区标明）；3）**核心术语与风险口径**。
  - **按故事线分组的五列表格**：`| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |`，分节对应“实验底座与任务范围依据”、各段核心故事（`C1`/`C2`/`C3`）及“早期辅助记录（仅附录背景备查）”。
- **待办事项与预算排期（`todo.md`）**：按标准格式维护：
  - 顶部状态摘要与算力 / API 预算说明。
  - **`## 1. 已完成实验封板总表（P0 – P2）`**：已验收里程碑（`- [x] **P0｜...** — **已完成**`）及其精确指标与台账编号（如 `台账 E1–E2 升 A`）。
  - **`## 2. 当前推进中与待办事项（按优先级分级）`**：进行中或未完成的实验/工程任务（`P1`/`P2`）以及零实验开销的写作、制图、内部预审与制品打包任务（`P3.1`–`P3.3`）。
  - **`## 3. 决策记录与待确认问题`**：开放性异常、关键权衡与已落定决策日志。

### 2. 按投稿轮次隔离稿件目录

- 期刊官方原始模板统一放入 `docs/manuscripts/latex_templates/` 并加入 `.gitignore`，避免模板文件膨胀污染仓库。
- 每次新投稿在 `docs/manuscripts/` 下新建 `<JournalAbbr>_manuscript/`（例如 `IPM_manuscript/`）；同一期刊重投则加轮次或年份后缀（如 `IPM_manuscript_r2/`），转投新期刊则新建独立目录。
- 在 `<JournalAbbr>_manuscript/` 内部：
  - 所有 `.tex`、`.bib`、`.cls`、`.bst` 保持**扁平放置**在稿件根目录，便于沙盒编译与 `latexdiff`。
  - 成品图放入 `figures/`（LaTeX 优先矢量 PDF；Word 期刊可用 PNG/SVG）。
  - 可编辑图表源文件（`.pptx`、`.svg`、`.drawio`）放入 `figure_edit/`，且禁止把 `.pptx` 提交进 Git。
  - 论文数据统一放入 `datas/`，并配套撰写 `datas/README.md` 写明数据来源与处理脚本链路。

### 3. 配置 `.gitignore` 与独立文档 Commit

- 确保 `.gitignore` 忽略 `docs/manuscripts/latex_templates/`、`docs/manuscripts/**/figure_edit/*.pptx` 及 LaTeX 编译临时文件（`*.aux`、`*.log`、`*.bbl` 等）。
- 禁止复制出 `*_old.md`、`*_v2.md` 等备份文件，历史版本统一交由 Git 追溯。
- 每当更新三文档（`master_design.md`、`claims_ledger.md`、`todo.md`）时，单独创建一个 `docs:` Git Commit，与训练/业务代码提交彻底解耦。

## 常见踩坑提醒

- **把代码改动和三文档修改混在同一个 Commit**：导致日后无法清晰追溯科研思路为何变更。
- **把 `.pptx` 或官方模板提交到 Git**：迅速把仓库体积撑爆。
- **漏写 `datas/README.md`**：数月后 Rebuttal 时无法核对某张表的精确出处，极其耗时。
- **`.tex` 文件嵌套过深子目录**：容易破坏图片相对路径并使返修阶段 `latexdiff` 变得脆弱。

## 可选 Rebuttal-Sidecar MCP 加速

本技能在纯文件与 Git 环境下可 **100% 独立使用**；当连接了 `rebuttal-sidecar` MCP 服务时，还可执行以下加速操作：
- 调用 `read_research_doc` / `save_research_doc` 直接读取或按模板初始化三文档，并实时刷新桌面端视图。
- 调用 `list_paper_manuscripts` 查看发现的所有稿件、附属文档及 Git / `_archive` 对比基线。
