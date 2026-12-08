<div align="center">

<img src="assets/icon.png" width="84" height="84" alt="Rebuttal Sidecar Logo" />

# Rebuttal Sidecar

**面向学术论文返修与专利交底全生命周期的本地轻量级 AI 协同桌面工作台**

[![Release](https://img.shields.io/badge/release-v1.2.1-4f46e5?style=flat-square)](https://github.com/CleckToStart/Rebuttal-Sidecar/releases)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20(x64)-0ea5e9?style=flat-square)](https://github.com/CleckToStart/Rebuttal-Sidecar/releases)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP%20%26%20Stdio-10b981?style=flat-square)](#-mcp-%E4%B8%8E-ai-agent-%E5%8D%8F%E5%90%8C)
[![Build](https://img.shields.io/badge/build-Nuitka%20%2B%20Inno%20Setup-f59e0b?style=flat-square)](build_nuitka.ps1)
[![License](https://img.shields.io/badge/license-MIT-64748b?style=flat-square)](LICENSE)

**简体中文** | [English](README_EN.md)

[核心特性](#-核心特性) ·
[快速开始](#-快速开始) ·
[MCP 与 AI 协同](#-mcp-与-ai-agent-协同) ·
[内置 Agent Skill](#-内置-agent-skill论文全生命周期-7-件套) ·
[系统架构](#-系统架构) ·
[命令行与打包](#-命令行参数与打包) ·
[开源协议](#-开源协议)

</div>

---

## 为什么选择 Rebuttal Sidecar？

科研人员在顶会/期刊 Major Revision 与中国专利交底书撰写阶段，往往需要在本地编辑器、TeX 命令行、Word 批注、网盘历史版本与 AI 编程助手之间频繁切换。**Rebuttal Sidecar** 作为独立于编码工具的本地桌面伴侣（Sidecar），在不污染原始工程目录、不强制绑定特定 AI 客户端的前提下，提供开箱即用的可视化审阅、版本溯源与 AI 闭环能力。

| 传统痛点 | Rebuttal Sidecar 解决方案 |
| :--- | :--- |
| `latexdiff` 与编译产物（`.aux` / `.log` / `diff.tex`）污染 Git 工作区 | 所有预处理、Diff 与 LaTeX 构建均隔离在 `%TEMP%/rebuttal_sidecar/` 沙盒中执行 |
| 重命名目录或拆分 `.tex` 子文件后难以找回投稿时的 Git 基准 | 只读提取 Git Tag / 分支 / 提交与 `_archive`，自动跨目录重定位并展开多文件 `\input` 树 |
| 专利交底书 Markdown ↔ Word 往返转换繁琐，代理红线与批注散落难追 | 一键导出规范 Word `.docx`，原生解析代理修订红线（Track Changes）与批注并闭环管理 |
| 多件专利年费与 OA 期限易遗忘，普通轮询计时器在电脑休眠后漂移 | 本地持久化绝对 UTC 节点，结合 Win32 `WM_POWERBROADCAST` 休眠唤醒校准与原生 Toast |
| 每次打开 IDE / CLI Agent 都重复拉起整套 Python 与文件监听器 | 原生支持 **Streamable HTTP** 与 **Stdio 代理复用** MCP Server，内置 ConPTY 终端一键拉起 |

---

## 核心特性

### 1. 论文管理工作台（Paper Lifecycle Workbench）

- **灵活目录发现与三文档底座**：兼容 `docs/manuscripts/`、`docs/manuscript/`、`manuscripts/`、`papers/` 及单稿直开等多种工程结构，自动排除 `latex_templates/` 等模板目录，内置 `docs/` 三文档（`master_design.md` / `claims_ledger.md` / `todo.md`）状态监测与编辑器。
- **零污染沙盒编译**：自动展平嵌套 `\input` / `\include` 与注释清洗，支持全局缓存水合（Hydration），不向论文源码目录写入任何构建临时文件。
- **多视图 PDF、MCP 中英对照与透视洞察**：基于懒加载 **PDF.js** 提供 `Diff 对比`、`Clean 净版`、`双栏对照`；新增委托 MCP Agent 自动翻译并导出标准中文稿的 **「中英对照」** 视图（含英文改动过期标黄），以及集结 6 维投稿前体检红绿灯、主张溯源矩阵、抗附录偏置分布雷达与返修三栏透视镜的 **「透视洞察」** 工作台。
- **跨结构 Git / 归档基准**：支持任意提交、Tag、分支或 `_archive` 本地目录作为对比基准，即使经历过目录重构或章节拆分仍可准确还原旧版。
- **审稿意见闭环看板**：在稿件目录维护原子写入的 `.rebuttal_todo.json`，支持按审稿人与状态（`待处理` / `AI 已改待核` / `已确认`）筛选，一键导出 Markdown 或 LaTeX 点对点 Rebuttal 回复信（自定义保存路径）。
- **附属文档与可配置工具链**：自动识别 `Title Page`、`Highlights`（含逐条字数红线校验）、`Cover Letter` 与 `Declaration`；默认关闭自动编译避免占用 CPU，内置并行 TeX 工具链检测与 MiKTeX / TeX Live 镜像引导。

### 2. 专利管理工作台（Patent Lifecycle Workbench）

- **Markdown ↔ Word 双向闭环**：在 `disclosure.md` 中结合 AI 高效撰写技术交底书，支持按自定义保存路径导出标准结构中文专利交底书 `.docx`；代理师返回的 `.docx` 修改稿自动解析保留新增/删除红线与批注上下文。
- **透明版本快照与对称 Diff**：内置基于独立 Git 的无感本地快照引擎与里程碑标签（`v1-交底初稿`、`v2-代理返回` 等），提供对称卡片式 `基准版本 A (旧) ⇄ 目标版本 B (新)` 跨版本、跨格式（`.md` / `.docx`）比对与快捷一键对调。
- **代理 / OA 模糊意见拆解闭环**：支持集中录入代理/审查员原始模糊表述，结构化拆解修改措施、反问确认点与回复草稿，一键生成专利代理沟通确认单（Markdown / Word）。
- **附图、标号与表格工作台**：可视化管理 `figures/` 说明书附图、排序与正文引用状态监测；支持按交底书章节定位一键插入附图引用、101/102 等附图标记声明核查与一键收录，以及内置可编辑表格模板（现有技术对比、实验对比、模块功能表）并随交底书无缝导出为 Word 规范表格。
- **CNIPA 生命周期与全局提醒管理**：支持发明（20 年）/ 实用新型（10 年）/ 外观设计（15 年）法定年费与 0% / 70% / 85% 费减推算、自定义 OA 截止节点、批量管理所有登记专利的提醒/静音开关，并支持 Windows 每日计划任务与可选 SMTP 邮件附加通知。

### 3. MCP 与 AI Agent 协同

Rebuttal Sidecar 实现并暴露了 **Agent-Agnostic（不绑定特定 CLI 客户端）** 的标准 MCP Server：

- **双传输模式自动复用**：同时支持 Streamable HTTP（`/mcp`）与 Stdio（`RebuttalSidecar.exe --mcp`）；Stdio 模式会通过本地 `runtime.json` 自动发现并无感代理至正在运行的桌面端实例，仅在无桌面实例时以无冗余文件监听的轻量模式兜底启动。
- **内置 ConPTY 终端抽屉（`Ctrl+\``）**：原生纯 Python Windows ConPTY 伪终端 + 按需懒加载 `xterm.js`，支持自定义 Shell（`pwsh` / `powershell` / `cmd`）与任意 CLI Agent 启动预设（如 `claude`、`codex`、`gemini` 等），自动注入 `REBUTTAL_SIDECAR_URL`、`REBUTTAL_SIDECAR_MCP_URL` 与当前活跃项目路径。

### 4. 桌面交互体验与 Windows 系统加固

- **简洁流畅的双栏交互**：左侧边栏统一集成「论文返修 / 专利管理」切换（展开态与收起态均可用）；全量覆盖 **12 处删除操作**的两级二次确认（项目级移除使用正中确认弹窗，附图/表格/标号/意见卡/终端等小项删除在点击处弹出纯图标 `✓` / `✕` 悬浮框并带悬停高亮）；关闭按钮支持询问「最小化窗口 / 直接退出」及偏好记忆。
- **低功耗与内存回收（Idle Hibernation）**：PDF.js 仅在论文视图按需启用 Worker 并在渲染完成后及时销毁 AST，切离或最小化后自动释放 Canvas 显存与 `xterm.js` 前端实例；后端感知前端 SSE/可见性连接状态，闲置时自动释放文档/Git 缓存并执行内存回收；Watcher 回调前置过滤 `.aux`/`.log`/`.tmp`/`.git` 等无关变更风暴。
- **Windows 进程树与系统稳定性**：
  - **Windows Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`)**：所有 TeX 编译、工具探测、ConPTY Shell 与派生 Agent 子进程均纳入全局 Job Object，软件异常退出或被结束时由内核自动清理整棵子进程树，彻底杜绝僵尸进程与文件句柄锁死。
  - **管道防死锁与单实例唤醒**：`run_cmd()` 统一使用 `CREATE_NO_WINDOW` 与安全流排空避免 4KB 缓冲区挂起；通过命名互斥锁 `CreateMutexW` 实现单实例防双开，重复启动自动唤醒并前置已有窗口。
  - **休眠校准与原生 Toast**：纯 `ctypes` 隐藏消息窗口监听 `WM_POWERBROADCAST`（`PBT_APMRESUMEAUTOMATIC`）与 `WM_TIMECHANGE`，唤醒瞬间重算下一绝对 UTC 节点；通过注册 `AppUserModelID` 发送 WinRT 原生 Toast 通知，并启用 `faulthandler` 与 `RegisterApplicationRestart` 记录异常现场。

---

## 快速开始

### 方式一：Windows 安装包（推荐）

前往 [GitHub Releases](https://github.com/CleckToStart/Rebuttal-Sidecar/releases) 下载最新安装包：

- `RebuttalSidecar-Setup-1.2.1.exe`（基于 Nuitka `--standalone` + Inno Setup 打包，支持单安装包按需勾选 **完整版 / 仅论文返修 / 仅专利管理**；日后可随时重跑安装包无损增删模块，多模块下也可在应用设置中随时开关，内置右键菜单「用 Rebuttal Sidecar 打开」与桌面图标选项）。

安装后可直接点击侧边栏底部的 **「加载示例返修工程」** 或 **「加载示例专利工程」**，零配置体验全套功能。

### 方式二：从源码运行（开发者模式）

**环境要求**：Windows 10 / 11 (x64)，Python 3.10+（推荐 3.12），可选安装 MiKTeX / TeX Live 与 Git。

```powershell
# 1. 克隆仓库
git clone https://github.com/CleckToStart/Rebuttal-Sidecar.git
cd "Rebuttal Sidecar"

# 2. 创建虚拟环境并安装依赖
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 3. 启动桌面应用（可选传入科研工程目录）
.venv\Scripts\python.exe src\main.py "E:\path\to\your\paper_or_repo"

# 或以无窗口本地 HTTP/SSE 服务启动
.venv\Scripts\python.exe src\main.py --headless --port 8765
```

---

## MCP 与 AI Agent 协同

在桌面端点击顶栏 **「🔌 MCP」** 即可查看实时接入地址与可直接复制的客户端配置模板。任意支持 Stdio MCP 的 AI 客户端（如 Claude Code、Codex、Cursor、Gemini CLI、Antigravity 等）均可按以下方式接入：

```json
{
  "mcpServers": {
    "rebuttal-sidecar": {
      "command": "C:\\Program Files\\RebuttalSidecar\\RebuttalSidecar.exe",
      "args": ["--mcp"]
    }
  }
}
```

> [!TIP]
> 当桌面端已在运行时，`--mcp` 会自动复用桌面端 HTTP `/mcp` 端点（避免重复启动文件监听与状态冲突）；软件未启动时，`--mcp` 会自动以轻量独立模式完成所有读写、快照与 Word/Diff 操作。

<details>
<summary>查看完整 23 个内置 MCP 工具列表</summary>

| 工具名称 | 所属工作台 | 功能说明 |
| :--- | :---: | :--- |
| `get_sidecar_status` | 全局 | 获取当前工作区、活跃稿件、活跃专利目录、编译与提醒状态 |
| `list_projects` | 全局 | 列出历史论文工作区与专利项目库（含置顶、阶段与提醒状态） |
| `open_project` | 全局 | 打开、新建或切换当前活跃论文工作区或专利项目 |
| `list_paper_manuscripts` | 论文 | 列出当前工程内所有稿件、附属文档及可用 Git/`_archive` 基线 |
| `read_research_doc` | 论文 | 读取 `docs/` 下科研三文档（`master_design.md` / `claims_ledger.md` / `todo.md`） |
| `save_research_doc` | 论文 | 原子写入或按规范模板初始化 `docs/` 下科研三文档并同步刷新前端 |
| `get_bilingual_segments` | 论文 | 抽取结构化英文 LaTeX 段落（含哈希与翻译状态），供 AI 逐段翻译 |
| `save_bilingual_translation` | 论文 | 回写段落中文译文、生成标准中文稿 `<entry>_zh.md` 并刷新中英对照视图 |
| `audit_paper_insights` | 论文 | 供 AI 执行第一层静态体检快筛（正附录参数/表格统计/AI 腔/台账对齐），排查误报或真问题 |
| `resolve_insight_finding` | 论文 | 由 AI 将核查确认的静态误报归档消除（持久化于 `.rebuttal_insights_override.json`） |
| `list_review_todos` | 论文 | 读取审稿意见看板列表，支持按审稿人与处理状态筛选 |
| `upsert_review_todo` | 论文 | 新增或更新 `.rebuttal_todo.json` 审稿意见条目与回复草稿 |
| `delete_review_todo` | 论文 | 删除指定 ID 的审稿意见条目 |
| `export_rebuttal_letter` | 论文 | 按审稿人汇总导出 Markdown 或 LaTeX 格式 Rebuttal 回复信 |
| `trigger_latex_compile` | 论文 | 触发指定稿件的沙盒 `latexdiff` 与 PDF 编译 |
| `get_patent_overview` | 专利 | 获取专利元数据、文档清单、附图标号核查、快照与年费预警 |
| `read_patent_document` | 专利 | 读取 Working Tree 或历史快照中的 `.md`/`.docx` 内容与修订批注 |
| `save_patent_markdown` | 专利 | 安全写入或局部更新交底书 `disclosure.md` 并刷新前端状态 |
| `diff_patent_documents` | 专利 | 执行跨版本、跨格式（Markdown ↔ Word）段落级差异比对 |
| `patent_feedback_manage` | 专利 | 录入代理/审查模糊原文、拆解维护结构化意见卡与导出确认单 |
| `patent_check_numerals` | 专利 | 核查附图标记在交底书正文与导出稿中的一致性与遗漏标号 |
| `patent_snapshot_and_export` | 专利 | 列举快照、保存带里程碑标签的版本快照或导出规范 Word 交底书 |

</details>

---

## 内置 Agent Skill（论文全生命周期 7 件套）

仓库内置符合开源 [Agent Skills](https://agentskills.io/) 开放标准的 **7 个科研全生命周期技能**（英文运行版详见 [`skills/README.md`](skills/README.md)；如需人工查阅各技能细则，另提供[**中文阅读版文档（仅供阅读，不打包进安装包与软件）**](docs/skills-zh/README.md)），均采用**双栖设计**：脱离本软件也可基于本地文件与 Git **100% 独立运作**；接入 `rebuttal-sidecar` MCP 后自动联动桌面端刷新与确定性沙盒能力（专注科研直觉、文献、实验台账、写作、审稿与返修，不包含绘图类技能）：

| 阶段 | Skill 目录 | 中文阅读版 | 核心能力与规范要点 |
| :--- | :--- | :--- | :--- |
| **0. 文档底座** | [`research-docs-workflow`](skills/research-docs-workflow/SKILL.md) | [阅读](docs/skills-zh/research-docs-workflow.md) | 严格收敛为 `docs/` 三文档（主文档/台账/待办）、分期刊平铺稿件隔离、`latex_templates/` 与 `.pptx` 屏蔽、独立文档 Commit |
| **1. 选题与直觉** | [`research-idea-and-intuition`](skills/research-idea-and-intuition/SKILL.md) | [阅读](docs/skills-zh/research-idea-and-intuition.md) | 苏格拉底式问题收敛、五维价值框（Higher/Faster/Stronger/Cheaper/Broader）、MECE 与审稿前 3 分钟测试、概念硬核评审 |
| **2. 文献与证据** | [`literature-and-evidence`](skills/literature-and-evidence/SKILL.md) | [阅读](docs/skills-zh/literature-and-evidence.md) | 按机制聚类的对比矩阵、带日期的竞品追踪、显式研究筛选边界（Study Screening）与零幻觉 BibTeX 核验 |
| **3. 实验与台账** | [`experiment-and-ledger`](skills/experiment-and-ledger/SKILL.md) | [阅读](docs/skills-zh/experiment-and-ledger.md) | 对齐 `claims_ledger.md` 的对照与消融协议、`Proposed/Executed/Verified` 状态隔离、`datas/README.md` 溯源与每轮结论闭环 |
| **4. 写作与人味化** | [`academic-paper-writing`](skills/academic-paper-writing/SKILL.md) | [阅读](docs/skills-zh/academic-paper-writing.md) | 4 拍摘要、漏斗/七要素引言、证据前置叙事、分章节去黑话与长名词拆解、去 AI 味、正附录强一致与符号单一含义卫生规范及附属文档撰写 |
| **5. 审稿与完整性** | [`paper-review-and-integrity`](skills/paper-review-and-integrity/SKILL.md) | [阅读](docs/skills-zh/paper-review-and-integrity.md) | 双轨预审（P0 仅正文人类代理 + P1 全文技术核查以消解附录偏置）、多端数值/公式一致审计、引用核查与双盲合规门禁 |
| **6. 返修与转投** | [`paper-rebuttal-workflow`](skills/paper-rebuttal-workflow/SKILL.md) | [阅读](docs/skills-zh/paper-rebuttal-workflow.md) | 审稿意见原子拆解、`[Main]`/`[Appendix]` 先修后收拢回复策略、修改块双向关联核验、转义回复信导出与拒稿转投迁移 |

### 一键导入到 AI 编程助手

支持 `npx skills` 或按目录复制单个/全套技能到对应客户端的技能目录（详见 [`skills/README.md`](skills/README.md)）：

```bash
# 使用 Agent Skills CLI 一键安装全套技能
npx skills add CleckToStart/Rebuttal-Sidecar
```

| 客户端 / Agent | 项目级目录 | 全局目录 |
| :--- | :--- | :--- |
| **Claude Code** | `.claude/skills/<skill-name>/` | `~/.claude/skills/<skill-name>/` |
| **OpenAI Codex** | `.agents/skills/<skill-name>/` | `~/.agents/skills/<skill-name>/` |
| **Cursor** | `.cursor/skills/<skill-name>/` | `~/.cursor/skills/<skill-name>/` |
| **Antigravity / Gemini CLI** | `.gemini/antigravity/skills/<skill-name>/` | `~/.gemini/antigravity/skills/<skill-name>/` |

---

## 系统架构

```mermaid
flowchart LR
    subgraph UI["桌面与前端层 (PyWebView2 + Alpine.js)"]
        WB["双工作台 UI<br/>(论文返修 / 专利管理)"]
        PDF["PDF.js Worker<br/>(按需懒加载 / 闲置销毁)"]
        TERM_UI["xterm.js 抽屉<br/>(动态脚本注入 / 闲置释放)"]
    end

    subgraph Core["本地守护核心 (src/server.py)"]
        HTTP["Bottle ThreadingWSGI + SSE Broker"]
        LIFE["Idle Hibernation<br/>(SSE & 可见性感知内存回收)"]
        DIFF_POOL["Diff Worker Pool<br/>(独立线程解析与对比)"]
        MCP["MCP Server<br/>(/mcp HTTP & --mcp Stdio 代理)"]
        PTY["ConPTY Manager<br/>(Pure Python Win32 伪终端)"]
    end

    subgraph Engine["本地引擎与 Windows 加固"]
        TEX["沙盒 LaTeX 引擎<br/>(diff_engine / watcher 预过滤)"]
        PAT["专利引擎<br/>(docx_engine / patent_vcs)"]
        WIN32["Win32 系统层<br/>(Job Object / Mutex / WM_POWERBROADCAST / Toast)"]
    end

    UI <-->|"HTTP / SSE"| HTTP
    PDF <-->|"PDF 流"| HTTP
    TERM_UI <-->|"ConPTY Stream"| PTY
    HTTP --> LIFE
    HTTP --> DIFF_POOL
    HTTP --> MCP
    DIFF_POOL --> TEX
    DIFF_POOL --> PAT
    TEX --> WIN32
    PTY --> WIN32
```

---

## 命令行参数与打包

### 命令行参数（`src/main.py`）

| 参数 | 说明 |
| :--- | :--- |
| `workspace` | 可选位置参数，启动时直接打开指定的论文工程目录 |
| `--headless` | 仅启动本地 HTTP/SSE 与调度服务，不创建桌面窗口 |
| `--port <N>` | 指定监听端口（默认 `0` 自动分配空闲端口） |
| `--mcp` | 以标准 MCP Stdio JSON-RPC 模式运行（自动代理至桌面端） |
| `--standalone` | 配合 `--mcp` 使用，强制以独立模式运行而不代理至桌面端 |
| `--connect-url <URL>` | 配合 `--mcp` 使用，显式指定目标 HTTP `/mcp` 端点 |
| `--check-reminders` | 执行一次多专利到期检查并触发桌面/邮件通知后退出（供 Windows 计划任务调用） |
| `--allow-multi` | 跳过单实例互斥检查，允许同时打开多个桌面窗口 |
| `--modules <list>` | 覆盖启用模块（如 `paper`、`patent` 或 `paper,patent`，调试与按需隔离可用） |

### 目录结构

```text
Rebuttal Sidecar/
├── src/                        # 核心后端源码
│   ├── main.py                 # 桌面入口、单实例 Mutex、Win32 电源监控、崩溃日志捕获
│   ├── server.py               # Bottle HTTP/SSE 服务、Idle Hibernation 与 API 路由
│   ├── mcp_server.py           # 标准 MCP Server（Streamable HTTP & Stdio 代理）
│   ├── diff_engine.py          # 沙盒化 LaTeX 展平、latexdiff 与并发编译调度
│   ├── docx_engine.py          # Markdown ↔ Word (.docx) 转换与修订红线/批注解析
│   ├── patent_manager.py       # 专利项目扫描、章节插入、附图/表格/标号一致性核查
│   ├── patent_timeline.py      # CNIPA 年费推算、绝对 UTC 电源感知调度与 WinRT Toast
│   ├── patent_vcs.py           # 无感本地专利 Git 快照与二进制历史读取
│   ├── watcher.py              # Watchdog 文件监听器（前置扩展名丢弃与防抖）
│   ├── scanner.py              # 论文仓库扫描与跨重构/拆分 Git 基线追踪
│   ├── terminal_manager.py     # 纯 Python Windows ConPTY 伪终端与预设管理
│   ├── proc_utils.py           # Windows Job Object 子进程树管理与安全子进程封装
│   └── ...
├── web/                        # 零构建前端资源（Alpine.js + 原生 CSS + 懒加载 PDF.js / xterm.js）
├── skills/                     # 开源标准 Agent Skills（随软件打包并支持 npx skills 安装）
├── docs/skills-zh/             # 7 件套 Skill 简体中文阅读版（仅供人类阅读，不打包进软件）
├── installer/                  # Inno Setup 6 安装包脚本（中文向导、AppUserModelID 与右键菜单）
├── tests/                      # Pytest 端到端集成测试与系统加固测试
├── build_nuitka.ps1            # Nuitka --standalone / --onefile 与安装包一键构建脚本
├── README.md                   # 默认简体中文项目说明
├── README_EN.md                # 英文版项目说明
└── pyproject.toml              # 项目元数据与依赖定义
```

### 运行测试与本地打包

```powershell
# 运行全量自动化测试（覆盖编译沙盒、DOCX、MCP、终端、专利全流程与系统加固）
.venv\Scripts\python.exe -m pytest -v

# 安装 Nuitka 构建依赖
.venv\Scripts\python.exe -m pip install -e ".[build]"

# 编译快速启动版（--standalone DLL 目录模式，输出至 dist\RebuttalSidecar\）
powershell -ExecutionPolicy Bypass -File .\build_nuitka.ps1

# 编译并生成 Windows 安装包（需安装 Inno Setup 6，输出 dist\RebuttalSidecar-Setup-1.2.1.exe）
powershell -ExecutionPolicy Bypass -File .\build_nuitka.ps1 -Installer
```

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
