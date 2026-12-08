import Alpine from "/vendor/alpine.esm.min.js";
import { renderAcademicText } from "/academic_render.js";

let _pdfjsPromise = null;
let _pdfWorker = null;
const _activePdfDocs = new Set();
const _pdfDocCache = new Map();
const _pdfSlotMeta = new WeakMap();
let _pdfIntersectionObserver = null;
const _bilingualHtmlCache = new Map();
let _xtermLoadPromise = null;
const _termInstances = new Map();

async function getPdfJs() {
  if (!_pdfjsPromise) {
    _pdfjsPromise = import("/pdfjs/pdf.min.mjs").then((lib) => {
      lib.GlobalWorkerOptions.workerSrc = "/pdfjs/pdf.worker.min.mjs";
      return lib;
    });
  }
  return _pdfjsPromise;
}

function getOrCreatePdfWorker(pdfjsLib) {
  if (!_pdfWorker && typeof pdfjsLib?.PDFWorker === "function") {
    _pdfWorker = new pdfjsLib.PDFWorker({ name: "sidecar-pdf-worker" });
  }
  return _pdfWorker || undefined;
}

function _loadScriptOnce(src) {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[data-lazy-src="${src}"]`);
    if (existing && existing.dataset.loaded === "1") {
      resolve();
      return;
    }
    const s = document.createElement("script");
    s.src = src;
    s.dataset.lazySrc = src;
    s.onload = () => {
      s.dataset.loaded = "1";
      resolve();
    };
    s.onerror = () => reject(new Error(`加载 ${src} 失败`));
    document.head.appendChild(s);
  });
}

async function ensureXtermLoaded() {
  if (window.Terminal && window.FitAddon?.FitAddon) return;
  if (!_xtermLoadPromise) {
    _xtermLoadPromise = (async () => {
      if (!document.querySelector('link[href="/vendor/xterm/xterm.css"]')) {
        const link = document.createElement("link");
        link.rel = "stylesheet";
        link.href = "/vendor/xterm/xterm.css";
        document.head.appendChild(link);
      }
      await _loadScriptOnce("/vendor/xterm/xterm.js");
      await _loadScriptOnce("/vendor/xterm/addon-fit.js");
    })().catch((err) => {
      _xtermLoadPromise = null;
      throw err;
    });
  }
  return _xtermLoadPromise;
}

const STATUS_CYCLE = ["pending", "agent_done", "verified"];
const COMPANION_DEFAULTS = {
  title_page: "title_page.tex",
  highlights: "highlights.tex",
  cover_letter: "cover_letter.tex",
  declaration: "declaration.tex",
};

async function apiJson(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

function readBoolPref(key, fallback) {
  try {
    const val = localStorage.getItem(key);
    return val === null ? fallback : val === "1";
  } catch {
    return fallback;
  }
}

function writeBoolPref(key, value) {
  try {
    localStorage.setItem(key, value ? "1" : "0");
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

function sidecarApp() {
  return {
    workspace: {
      project_root: "",
      manuscripts_dir: "",
      manuscripts: [],
      archive_baselines: [],
      recent_workspaces: [],
      workspace_history: [],
      research_docs: [],
    },
    activeManuscript: "",
    activeDocTarget: { type: "main", name: "", role: "Main", compilable: true, kind: "tex" },
    companionViewMode: "pdf",
    companionData: { name: "", content: "", bullets: [] },

    baselines: { archive: [], git: [], meta: {} },
    selectedBaselineKey: "",
    _lastValidBaselineKey: "",
    includeAllGitCommits: false,
    showCustomRefModal: false,
    customGitRef: "",
    isVerifyingRef: false,
    manuscriptEngine: "auto",

    todos: [],
    reviewerFilter: "ALL",
    statusFilter: "ALL",

    settings: {
      auto_compile: false,
      debounce_ms: 800,
      tex_bin_dir: "",
      perl_path: "",
      default_engine: "auto",
      recipe: "auto",
      extra_args: "",
      compile_timeout: 180,
      miktex_auto_install: false,
    },
    compilerForm: {},
    toolchain: {},
    compilerTab: "config",
    discoveredTexDirs: [],
    texMirrors: {},
    texLiveForm: { mirror: "tuna", mode: "gui" },
    texInstallStatus: { state: "idle", action: "", progress: "", logs: [], detected_bin_dir: "", message: "" },
    isDesktopShell: false,
    isWindowMaximized: false,

    compileStatus: {
      state: "idle",
      dirty: false,
      has_clean: false,
      has_diff: false,
      companion_pdfs: {},
      compiling_target: "",
      errors: [],
      log_tail: "",
      message: "",
    },
    isTriggeringCompile: false,

    sidebarExpanded: readBoolPref("rs_sidebar_expanded", true),
    todoCollapsed: readBoolPref("rs_todo_collapsed_v2", true),
    historySearch: "",

    viewMode: "diff",
    bilingualLoading: false,
    bilingualFilter: "all",
    bilingualRenderMode: "rich",
    bilingualEditId: "",
    bilingualEditDraft: "",
    bilingualState: {
      manuscript: "",
      entry_tex: "",
      zh_markdown_rel: "",
      zh_markdown_exists: false,
      summary: { total: 0, translated: 0, stale: 0, untranslated: 0, coverage_pct: 0 },
      segments: [],
    },
    insightsLoading: false,
    insightsSubTab: "overview",
    insightsSelectedTodoId: "",
    boardLedgerSearch: "",
    boardStrengthFilter: "ALL",
    boardTodoTab: "active",
    researchDocDirty: false,
    paperInsights: null,
    currentPage: 1,
    totalPages: 0,
    zoomScale: 1.15,
    autoFitPdf: readBoolPref("rs_auto_fit_pdf", true),
    openToolbarMenu: "",
    _singleZoomScale: null,
    _splitZoomScale: null,
    _pdfStageResizeObserver: null,
    _lastStageWidth: 0,
    _zoomRasterTimer: null,
    _renderToken: 0,
    _sse: null,

    showCompilerModal: false,
    appVersion: "1.2.1",
    autoCheckUpdate: true,
    showUpdateModal: false,
    updaterStatus: {
      state: "idle",
      has_update: false,
      current_version: "1.2.1",
      latest_version: "",
      release_name: "",
      release_notes: "",
      release_url: "https://github.com/CleckToStart/Rebuttal-Sidecar/releases",
      published_at: "",
      asset_name: "",
      download_url: "",
      asset_size: 0,
      downloaded_bytes: 0,
      progress_pct: 0,
      installer_path: "",
      checked_at: "",
      message: "",
      error: "",
    },
    showWorkspaceModal: false,
    workspaceInputPath: "",
    workspaceCustomName: "",
    showRenameModal: false,
    renameTarget: { path: "", name: "" },
    showCompanionModal: false,
    companionForm: { template: "title_page", filename: "title_page.tex" },
    confirmModal: { open: false, title: "", message: "", confirmText: "确认", onConfirm: null },
    inlineConfirm: { open: false, x: 0, y: 0, onConfirm: null },
    closeAction: "ask",
    autoStart: false,
    autoStartSupported: true,
    showCloseConfirmModal: false,
    closeRememberChoice: false,

    showTodoModal: false,
    showAdvancedTodoFields: false,
    todoForm: {
      isEdit: false,
      id: "",
      reviewer: "Reviewer #1",
      summary: "",
      target_location: "",
      status: "pending",
      response_draft: "",
    },
    showExportModal: false,
    exportFormat: "md",
    exportContent: "",
    exportIncludeDiffRefs: true,
    copyFeedback: "",
    diffHunks: [],
    rebuttalLinkage: {
      hunk_to_todos: {},
      unlinked_revised_todos: [],
      orphan_hunks: [],
      stale_links: [],
      summary: { total_hunks: 0, linked_hunks: 0, orphan_hunks: 0, total_todos: 0, linked_todos: 0, unlinked_revised_todos: 0 },
    },
    hunkPageMap: {},
    showHunkLinkModal: false,
    hunkLinkTargetTodo: null,
    hunkLinkSelected: [],
    hunkModalMode: "audit",
    showPaperExportModal: false,
    paperExportForm: { annotate_tags: true, letter_format: "md", include_diff_refs: true },
    isExportingPaper: false,
    showResearchDocModal: false,
    researchDocLoading: false,
    researchDocSaving: false,
    researchDocCurrent: { key: "master_design", label: "", filename: "", rel_path: "", path: "", exists: false, content: "", template: "" },
    researchDocDraft: "",
    showHelpModal: false,
    helpTab: "init",
    showAiTodoPopover: false,
    _popoverTimer: null,
    aiCopyTag: "",
    showErrorDrawer: false,
    toastMessage: "",
    toastActionLabel: "",
    toastActionPath: "",
    _toastTimer: null,

    // Patent Management Workbench State
    activeWorkbench: "paper",
    features: {
      installed: { paper: true, patent: true },
      prefs: { paper: true, patent: true },
      enabled: { paper: true, patent: true },
      installed_via: "default",
    },
    patentAlerts: [],
    patent: {
      patent_dir: "",
      meta: {},
      feedback: { patent: "", raw_batches: [], items: [] },
      documents: [],
      figures: [],
      schedule: { active_alerts: [], fee_schedule: [] },
      snapshots: [],
      numeral_check: { items: [], undeclared: [], missing_count: 0 },
      patent_history: [],
    },
    patentFeedbackCollapsed: readBoolPref("rs_patent_fb_collapsed", false),
    patentMainTab: "doc",
    patentDocRel: "disclosure.md",
    patentDocRev: "",
    patentDoc: { ext: "md", blocks: [], comments: [], track_changes: [], has_redlines: false, raw_markdown: "" },
    patentEditingMd: false,
    patentMdDraft: "",
    patentDiffForm: { left_rel: "disclosure.md", left_rev: "", right_rel: "disclosure.md", right_rev: "" },
    patentDiffResult: { summary: null, blocks: [] },
    patentMetaForm: { reference_numerals: [], custom_deadlines: [], fee_payments: [] },
    patentSourceFilter: "ALL",
    showRawInbox: false,
    showAiPatentPopover: false,
    _patentPopoverTimer: null,
    showPatentModal: false,
    showPatentSettingsModal: false,
    patentOpenForm: { path: "", name: "", patent_type: "invention" },
    showSnapshotModal: false,
    snapshotForm: { message: "", tag: "" },
    reminderForm: {
      advance_days: 30,
      task_registered: false,
      daily_time: "09:30",
      smtp: { enabled: false, host: "", port: 465, ssl: true, username: "", password: "", to_email: "" },
    },
    showSmtpConfig: false,
    showRawFeedbackModal: false,
    rawFeedbackForm: { source_label: "微信-专利代理师", raw_text: "" },
    showFeedbackItemModal: false,
    feedbackItemForm: {
      isEdit: false,
      id: "",
      source: "agent",
      category: "clarify_needed",
      original_fuzzy_note: "",
      action_plan: "",
      clarification_question: "",
      target_section: "",
      reply_draft: "",
      status: "pending",
    },
    showReplyExportModal: false,
    patentReplyExportContent: "",
    isExportingDocx: false,
    lightboxFigureUrl: "",
    patentStages: [
      { key: "drafting", label: "交底撰写" },
      { key: "agency_review", label: "代理修改" },
      { key: "filed", label: "递交受理" },
      { key: "prelim_exam", label: "初审" },
      { key: "substantive_exam", label: "实审 / OA" },
      { key: "granted", label: "授权维持" },
    ],

    showMcpModal: false,
    mcpSnippetTab: "json_http",
    skillsInfo: { skills: [], targets: [] },
    installingSkillTarget: "",
    mcpInfo: {
      enabled: true,
      fixed_port: 0,
      require_auth: false,
      auth_token: "",
      mcp_url: "",
      stdio_command: "",
      stdio_args: [],
      snippets: {},
      tools: [],
    },
    mcpForm: { enabled: true, fixed_port: 0, require_auth: false },

    terminalOpen: false,
    terminalHeight: 270,
    terminalToken: "",
    terminalConfig: { shell: "auto", presets: [] },
    terminalSessions: [],
    activeTerminalId: "",
    showTerminalPresetModal: false,
    terminalPresetForm: { shell: "auto", presets: [] },
    _termResizeObserver: null,
    _toolbarResizeObserver: null,
    figureCacheBust: 1,
    isLoadingPatentDoc: false,
    isRunningPatentDiff: false,
    toolbarCanScrollLeft: false,
    toolbarCanScrollRight: false,
    globalLoading: true,
    globalLoadingText: "正在加载 Rebuttal Sidecar...",
    winMorphing: false,
    _winMorphTimer: null,
    _resizeSyncTimer: null,
    patentAssetTab: "figures",
    insertTargetSection: "",
    showAllPatentRemindersModal: false,
    allPatentReminders: [],

    async init() {
      const bootTs = performance.now();
      window.addEventListener("rs-win-state", (e) => {
        if (e?.detail && typeof e.detail.maximized === "boolean") {
          const maxVal = Boolean(e.detail.maximized);
          if (this.isWindowMaximized !== maxVal) {
            this.isWindowMaximized = maxVal;
            this.triggerWindowMorph();
          }
        }
        if (e?.detail && typeof e.detail.minimized === "boolean") {
          this._handlePageVisibilityOrMinimize(Boolean(e.detail.minimized));
        }
      });
      window.addEventListener("rs-close-request", () => {
        this.closeWindow();
      });
      document.addEventListener("visibilitychange", () => {
        this._handlePageVisibilityOrMinimize(document.hidden);
      });
      await this.loadSettings();
      if (this.activeWorkbench === "patent" && this.isPatentEnabled()) {
        await this.loadPatentState();
        const tasks = [this.loadMcpInfo(), this.initTerminalMeta()];
        if (this.isPaperEnabled()) tasks.unshift(this.loadWorkspace());
        Promise.allSettled(tasks);
      } else {
        const tasks = [this.loadMcpInfo(), this.initTerminalMeta()];
        if (this.isPaperEnabled()) {
          await this.loadWorkspace();
        }
        if (this.isPatentEnabled()) tasks.unshift(this.loadPatentState());
        Promise.allSettled(tasks);
      }
      await this.syncDesktopShellState();
      this.connectSSE();
      this.$nextTick(() => {
        this.updateToolbarScrollState();
        this._ensurePdfStageObserver();
        if (!this._toolbarResizeObserver && typeof ResizeObserver !== "undefined" && this.$refs.toolbarTrack) {
          let rafId = 0;
          this._toolbarResizeObserver = new ResizeObserver(() => {
            if (rafId) return;
            rafId = requestAnimationFrame(() => {
              rafId = 0;
              this.updateToolbarScrollState();
            });
          });
          this._toolbarResizeObserver.observe(this.$refs.toolbarTrack);
        }
      });
      window.addEventListener("keydown", (e) => {
        if (e.ctrlKey && !e.altKey && (e.key === "`" || e.code === "Backquote")) {
          e.preventDefault();
          this.toggleTerminal();
        } else if (e.key === "Escape") {
          if (this.openToolbarMenu) this.openToolbarMenu = "";
          else if (this.inlineConfirm.open) this.closeInlineConfirm();
          else if (this.showUpdateModal) this.showUpdateModal = false;
          else if (this.showCloseConfirmModal) this.showCloseConfirmModal = false;
          else if (this.confirmModal.open) this.confirmModal.open = false;
        }
      });
      window.addEventListener("pointerdown", (e) => {
        if (this.openToolbarMenu && !e.target?.closest?.(".tb-menu")) {
          this.openToolbarMenu = "";
        }
        if (this.inlineConfirm.open && !e.target?.closest?.(".inline-confirm-box")) {
          this.closeInlineConfirm();
        }
      });
      window.addEventListener("scroll", () => {
        if (this.inlineConfirm.open) this.closeInlineConfirm();
      }, true);
      window.addEventListener("resize", () => {
        this.fitActiveTerminal();
        this.updateToolbarScrollState();
        this.scheduleAutoFitZoom(80);
        if (this.isDesktopShell) {
          clearTimeout(this._resizeSyncTimer);
          this._resizeSyncTimer = setTimeout(() => this.syncDesktopShellState(), 110);
        }
      });
      const elapsed = performance.now() - bootTs;
      const waitMs = Math.max(0, 260 - elapsed);
      setTimeout(() => {
        this.globalLoading = false;
      }, waitMs);
      setTimeout(() => {
        if (this.autoCheckUpdate) {
          this.checkForUpdates(true);
        }
      }, 2500);
    },

    updateToolbarScrollState() {
      const el = this.$refs.toolbarTrack;
      if (!el) return;
      this.toolbarCanScrollLeft = el.scrollLeft > 4;
      this.toolbarCanScrollRight = el.scrollLeft + el.clientWidth < el.scrollWidth - 4;
    },

    scrollToolbarBy(dx) {
      const el = this.$refs.toolbarTrack;
      if (!el) return;
      el.scrollBy({ left: dx, behavior: "smooth" });
    },

    onToolbarWheel(ev) {
      const el = this.$refs.toolbarTrack;
      if (!el || el.scrollWidth <= el.clientWidth + 2) return;
      if (Math.abs(ev.deltaY) >= Math.abs(ev.deltaX)) {
        el.scrollLeft += ev.deltaY;
        ev.preventDefault();
        this.updateToolbarScrollState();
      }
    },

    triggerWindowMorph() {
      if (this._winMorphTimer) clearTimeout(this._winMorphTimer);
      this.winMorphing = true;
      this._winMorphTimer = setTimeout(() => {
        this.winMorphing = false;
      }, 200);
    },

    async syncDesktopShellState() {
      if (this.isDesktopShell && window.pywebview?.api?.get_state) {
        try {
          const st = await window.pywebview.api.get_state();
          const next = Boolean(st?.maximized);
          if (this.isWindowMaximized !== next) {
            this.isWindowMaximized = next;
            this.triggerWindowMorph();
          }
        } catch {
          // Ignore before bridge initialization completes.
        }
      }
    },

    async minimizeWindow() {
      await window.pywebview?.api?.minimize?.();
    },

    async toggleMaximizeWindow() {
      const res = await window.pywebview?.api?.toggle_maximize?.();
      if (res && typeof res.maximized === "boolean") {
        if (this.isWindowMaximized !== res.maximized) {
          this.isWindowMaximized = res.maximized;
          this.triggerWindowMorph();
        }
      }
    },

    async closeWindow() {
      if (!this.isDesktopShell) return;
      if (this.closeAction === "minimize") {
        await this.minimizeWindow();
        return;
      }
      if (this.closeAction === "exit") {
        await window.pywebview?.api?.close?.();
        return;
      }
      this.closeRememberChoice = false;
      this.showCloseConfirmModal = true;
    },

    async confirmCloseAction(action) {
      this.showCloseConfirmModal = false;
      if (this.closeRememberChoice) {
        await this.updateCloseAction(action, false);
      }
      if (action === "minimize") {
        await this.minimizeWindow();
      } else {
        await window.pywebview?.api?.close?.();
      }
    },

    async updateCloseAction(action, notify = true) {
      try {
        const res = await apiJson("/api/settings/close-action", {
          method: "PUT",
          body: JSON.stringify({ close_action: action }),
        });
        this.closeAction = res.close_action || "ask";
        if (notify) {
          const labels = { ask: "每次询问", minimize: "最小化窗口", exit: "直接退出软件" };
          this.showToast(`关闭按钮行为已设为：${labels[this.closeAction] || this.closeAction}`);
        }
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async startWindowResize(edge) {
      const api = window.pywebview?.api;
      if (!api?.begin_resize) return;
      const ok = await api.begin_resize(edge);
      if (!ok) return;
      let pending = false;
      const onMove = () => {
        if (pending) return;
        pending = true;
        requestAnimationFrame(async () => {
          await api.step_resize();
          pending = false;
        });
      };
      const onUp = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
        api.end_resize();
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
    },

    showToast(msg, actionLabel = "", actionPath = "") {
      if (this._toastTimer) {
        clearTimeout(this._toastTimer);
        this._toastTimer = null;
      }
      this.toastMessage = msg;
      this.toastActionLabel = actionLabel;
      this.toastActionPath = actionPath;
      const delay = actionPath ? 6500 : 2800;
      this._toastTimer = setTimeout(() => {
        if (this.toastMessage === msg) {
          this.toastMessage = "";
          this.toastActionLabel = "";
          this.toastActionPath = "";
        }
      }, delay);
    },

    async revealPath(targetPath) {
      if (!targetPath) return;
      try {
        await apiJson("/api/system/reveal", {
          method: "POST",
          body: JSON.stringify({ path: targetPath }),
        });
      } catch (err) {
        this.showToast(`无法打开目录: ${err.message}`);
      }
    },

    toggleSidebar(next) {
      this.sidebarExpanded = typeof next === "boolean" ? next : !this.sidebarExpanded;
      writeBoolPref("rs_sidebar_expanded", this.sidebarExpanded);
      this.$nextTick(() => {
        this.updateToolbarScrollState();
        this.scheduleAutoFitZoom(60);
      });
      setTimeout(() => {
        this.updateToolbarScrollState();
        this.fitActiveTerminal();
        this.scheduleAutoFitZoom(40);
      }, 240);
    },

    toggleTodoCollapse() {
      this.todoCollapsed = !this.todoCollapsed;
      writeBoolPref("rs_todo_collapsed_v2", this.todoCollapsed);
      this.$nextTick(() => this.scheduleAutoFitZoom(60));
      setTimeout(() => this.scheduleAutoFitZoom(40), 240);
    },

    isCompiling() {
      return this.isTriggeringCompile || this.compileStatus.state === "compiling";
    },

    canCompileCurrentTarget() {
      if (!this.activeManuscript) return false;
      if (this.activeDocTarget.type === "companion") return Boolean(this.activeDocTarget.compilable);
      return true;
    },

    connectSSE() {
      if (this._sse) this._sse.close();
      const es = new EventSource("/api/events");
      es.addEventListener("WORKSPACE_UPDATED", async (e) => {
        this.applyWorkspace(JSON.parse(e.data));
        if (this.activeManuscript && this.activeDocTarget.type === "main") {
          await this.loadManuscriptState(this.activeManuscript);
        }
      });
      es.addEventListener("TODO_UPDATED", (e) => {
        const doc = JSON.parse(e.data);
        if (doc.manuscript === this.activeManuscript) {
          this.applyTodoDoc(doc);
        }
      });
      es.addEventListener("SETTINGS_UPDATED", (e) => {
        const data = JSON.parse(e.data);
        if (data.compiler) {
          this.settings = data.compiler;
          if (this.showCompilerModal && data.compiler.tex_bin_dir && !this.compilerForm.tex_bin_dir) {
            this.compilerForm.tex_bin_dir = data.compiler.tex_bin_dir;
          }
        }
        if (data.close_action) {
          this.closeAction = data.close_action;
        }
        if (data.features) {
          this.features = data.features;
        }
        if (data.active_workbench) {
          this.activeWorkbench = data.active_workbench;
        }
        if (typeof data.auto_check_update === "boolean") {
          this.autoCheckUpdate = data.auto_check_update;
        }
        if (typeof data.auto_start === "boolean") {
          this.autoStart = data.auto_start;
        }
      });
      es.addEventListener("UPDATE_STATUS", (e) => {
        const st = JSON.parse(e.data);
        this.updaterStatus = { ...this.updaterStatus, ...st };
        if (st.state === "error" && this.showUpdateModal && st.error) {
          this.showToast(st.error);
        }
      });
      es.addEventListener("TEX_INSTALL_STATUS", (e) => {
        const st = JSON.parse(e.data);
        this.texInstallStatus = st;
        if (st.state === "success" && st.detected_bin_dir) {
          this.compilerForm.tex_bin_dir = st.detected_bin_dir;
          this.probeToolchain();
        }
      });
      es.addEventListener("PATENT_UPDATED", (e) => {
        this.applyPatentState(JSON.parse(e.data));
      });
      es.addEventListener("PATENT_FILES_CHANGED", async () => {
        if (this.activeWorkbench === "patent" && this.patent.patent_dir && !this.patentEditingMd) {
          this.figureCacheBust += 1;
          await this.loadPatentState();
        }
      });
      es.addEventListener("FILES_CHANGED", (e) => {
        const info = JSON.parse(e.data);
        if (info.manuscript === this.activeManuscript) {
          this.compileStatus.dirty = true;
          this.compileStatus.message = `已修改: ${info.file}`;
        }
      });
      es.addEventListener("BILINGUAL_UPDATED", async (e) => {
        const info = JSON.parse(e.data);
        if (info.manuscript === this.activeManuscript && (this.viewMode === "bilingual" || this.bilingualState.manuscript === this.activeManuscript)) {
          await this.loadBilingualState(this.activeManuscript);
        }
      });
      es.addEventListener("DIFF_HUNKS_UPDATED", async (e) => {
        const info = JSON.parse(e.data);
        if (info.manuscript === this.activeManuscript) {
          await this.loadDiffHunks(this.activeManuscript);
        }
      });
      es.addEventListener("RESEARCH_DOCS_UPDATED", async (e) => {
        const info = JSON.parse(e.data);
        if (Array.isArray(info.research_docs)) {
          this.workspace.research_docs = info.research_docs;
        }
        if (this.viewMode === "insights") {
          await this.loadPaperInsights();
        }
        if (this.showResearchDocModal && !this.researchDocDirty && this.researchDocCurrent?.key) {
          await this.loadResearchDoc(this.researchDocCurrent.key);
        }
      });
      es.addEventListener("COMPILE_START", (e) => {
        const info = JSON.parse(e.data);
        if (info.manuscript === this.activeManuscript) {
          this.compileStatus.state = "compiling";
          this.compileStatus.errors = [];
          this.showErrorDrawer = false;
        }
      });
      es.addEventListener("COMPILE_SUCCESS", async (e) => {
        const st = JSON.parse(e.data);
        if (st.manuscript === this.activeManuscript) {
          this.isTriggeringCompile = false;
          this.compileStatus = st;
          this.showErrorDrawer = false;
          await this.loadDiffHunks(this.activeManuscript);
          if (this.activeDocTarget.type === "main") {
            if (!st.has_diff && this.viewMode === "diff") this.viewMode = "clean";
            await this.renderCurrentView(true, true);
          } else if (this.companionViewMode === "pdf") {
            await this.renderCompanionPdf(true, true);
          }
          this.showToast("编译完成");
        }
      });
      es.addEventListener("COMPILE_ERROR", (e) => {
        const st = JSON.parse(e.data);
        if (st.manuscript === this.activeManuscript) {
          this.isTriggeringCompile = false;
          this.compileStatus = st;
          this.showErrorDrawer = true;
        }
      });
      this._sse = es;
    },

    workspaceHistory() {
      if (Array.isArray(this.workspace.workspace_history) && this.workspace.workspace_history.length > 0) {
        return this.workspace.workspace_history;
      }
      return (this.workspace.recent_workspaces || []).map((p) => ({
        path: p,
        name: p.replace(/[/\\]+$/, "").split(/[/\\]/).pop() || p,
        last_manuscript: "",
        manuscript_count: 0,
        pinned: false,
      }));
    },

    filteredHistory() {
      const q = this.historySearch.trim().toLowerCase();
      const list = this.workspaceHistory();
      if (!q) return list;
      return list.filter((i) => i.name.toLowerCase().includes(q) || i.path.toLowerCase().includes(q));
    },

    isCurrentWorkspace(path) {
      return Boolean(this.workspace.project_root) && this.workspace.project_root.toLowerCase() === String(path).toLowerCase();
    },

    historyMeta(item) {
      if (item.last_manuscript) return `上次: ${item.last_manuscript}`;
      if (item.manuscript_count > 0) return `${item.manuscript_count} 篇稿件`;
      return item.path;
    },

    currentCompanions() {
      const m = (this.workspace.manuscripts || []).find((x) => x.name === this.activeManuscript);
      return m?.companions || [];
    },

    async togglePinWorkspace(item) {
      const res = await apiJson("/api/workspace/history", {
        method: "PATCH",
        body: JSON.stringify({ path: item.path, pinned: !item.pinned }),
      });
      this.workspace.workspace_history = res.workspace_history || [];
    },

    openRenameModal(item) {
      this.renameTarget = { path: item.path, name: item.name };
      this.showRenameModal = true;
    },

    async confirmRenameWorkspace() {
      if (!this.renameTarget.name.trim()) return;
      const res = await apiJson("/api/workspace/history", {
        method: "PATCH",
        body: JSON.stringify({ path: this.renameTarget.path, name: this.renameTarget.name.trim() }),
      });
      this.workspace.workspace_history = res.workspace_history || [];
      this.showRenameModal = false;
      this.showToast("已更新项目名称");
    },

    askConfirm({ title, message, confirmText = "确认", onConfirm }) {
      this.closeInlineConfirm();
      this.confirmModal = { open: true, title, message, confirmText, onConfirm };
    },

    async runConfirmAction() {
      const fn = this.confirmModal.onConfirm;
      this.confirmModal.open = false;
      if (fn) await fn();
    },

    askInlineConfirm(ev, onConfirm) {
      const boxW = 70;
      const boxH = 38;
      let cx = Math.floor(window.innerWidth / 2);
      let cy = Math.floor(window.innerHeight / 2);
      const rect = ev?.currentTarget?.getBoundingClientRect?.();
      if (rect && (rect.width > 0 || rect.height > 0)) {
        cx = rect.left + rect.width / 2;
        cy = rect.top - boxH - 6;
        if (cy < 8) cy = rect.bottom + 6;
      } else if (typeof ev?.clientX === "number" && typeof ev?.clientY === "number") {
        cx = ev.clientX;
        cy = ev.clientY - boxH - 8;
      }
      const x = Math.max(8, Math.min(window.innerWidth - boxW - 8, Math.round(cx - boxW / 2)));
      const y = Math.max(8, Math.min(window.innerHeight - boxH - 8, Math.round(cy)));
      this.inlineConfirm = { open: true, x, y, onConfirm };
    },

    closeInlineConfirm() {
      this.inlineConfirm = { open: false, x: 0, y: 0, onConfirm: null };
    },

    async runInlineConfirmAction() {
      const fn = this.inlineConfirm.onConfirm;
      this.closeInlineConfirm();
      if (fn) await fn();
    },

    requestRemoveWorkspace(item) {
      this.askConfirm({
        title: "移除历史项目",
        message: `确认将「${item.name}」从历史工程列表移除？仅移除记录，不会删除磁盘上的任何论文文件。`,
        confirmText: "确认移除",
        onConfirm: async () => {
          const res = await apiJson("/api/workspace/history", {
            method: "DELETE",
            body: JSON.stringify({ path: item.path }),
          });
          this.workspace.workspace_history = res.workspace_history || [];
          if (this.isCurrentWorkspace(item.path)) {
            if (this.workspace.workspace_history.length > 0) {
              await this.openWorkspacePath(this.workspace.workspace_history[0].path);
            } else {
              this.workspace = { ...this.workspace, project_root: "", manuscripts: [], active_manuscript: "" };
              this.activeManuscript = "";
            }
          }
          this.showToast("已从历史记录移除");
        },
      });
    },

    async loadWorkspace() {
      const ws = await apiJson("/api/workspace");
      this.applyWorkspace(ws);
      if (this.activeManuscript) {
        await this.loadManuscriptState(this.activeManuscript);
      }
    },

    applyWorkspace(ws) {
      this.workspace = ws;
      this.activeManuscript = ws.active_manuscript || (ws.manuscripts[0]?.name ?? "");
      const m = (ws.manuscripts || []).find((x) => x.name === this.activeManuscript);
      this.activeDocTarget = {
        type: "main",
        name: m?.entry_tex || "main.tex",
        role: "Main",
        compilable: true,
        kind: "tex",
      };
    },

    async selectMainManuscript(name) {
      this.activeManuscript = name;
      const m = (this.workspace.manuscripts || []).find((x) => x.name === name);
      this.activeDocTarget = {
        type: "main",
        name: m?.entry_tex || "main.tex",
        role: "Main",
        compilable: true,
        kind: "tex",
      };
      await this.loadManuscriptState(name);
    },

    async loadManuscriptState(name) {
      const allFlag = this.includeAllGitCommits ? "&all_commits=1" : "";
      this.hunkPageMap = {};
      const [baselines, todoDoc, status] = await Promise.all([
        apiJson(`/api/baselines?manuscript=${encodeURIComponent(name)}${allFlag}`),
        apiJson(`/api/todos?manuscript=${encodeURIComponent(name)}`),
        apiJson(`/api/compile/status?manuscript=${encodeURIComponent(name)}`),
      ]);
      this.baselines = baselines;
      this.applyTodoDoc(todoDoc);
      this.ensureSelectedBaselineOption();
      this._lastValidBaselineKey = this.selectedBaselineKey;
      this.compileStatus = status;
      this.showErrorDrawer = status.state === "error";
      await this.loadDiffHunks(name);
      // Automatically display cached Clean PDF when Diff PDF does not exist yet
      if (this.activeDocTarget.type === "main") {
        if (this.viewMode === "diff" && !status.has_diff && status.has_clean) {
          this.viewMode = "clean";
        }
        await this.renderCurrentView(false, true);
        if (this.viewMode === "bilingual") {
          await this.loadBilingualState(name);
        } else if (this.viewMode === "insights") {
          await this.loadPaperInsights(name);
        }
      }
    },

    async loadDiffHunks(manuscript = this.activeManuscript) {
      this.hunkPageMap = {};
      if (!manuscript) {
        this.diffHunks = [];
        this._recomputeLocalLinkage();
        return;
      }
      try {
        const res = await apiJson(`/api/diff/hunks?manuscript=${encodeURIComponent(manuscript)}`);
        this.diffHunks = res.hunks || [];
        if (res.linkage) this.rebuttalLinkage = res.linkage;
        else this._recomputeLocalLinkage();
      } catch {
        this.diffHunks = [];
        this._recomputeLocalLinkage();
      }
    },

    _recomputeLocalLinkage() {
      const hunks = this.diffHunks || [];
      const hunkMap = Object.fromEntries(hunks.map((h) => [h.id, h]));
      const hunkToTodos = {};
      const unlinkedRevised = [];
      let linkedTodos = 0;
      for (const item of this.todos || []) {
        const valid = (item.linked_hunks || []).filter((hid) => Boolean(hunkMap[hid]));
        for (const hid of valid) {
          if (!hunkToTodos[hid]) hunkToTodos[hid] = [];
          hunkToTodos[hid].push(item.id);
        }
        if (valid.length > 0) linkedTodos += 1;
        else if (item.status === "agent_done" || item.status === "verified") unlinkedRevised.push(item.id);
      }
      const orphanHunks = hunks.filter((h) => !hunkToTodos[h.id]).map((h) => h.id);
      this.rebuttalLinkage = {
        hunk_to_todos: hunkToTodos,
        unlinked_revised_todos: unlinkedRevised,
        orphan_hunks: orphanHunks,
        stale_links: [],
        summary: {
          total_hunks: hunks.length,
          linked_hunks: Object.keys(hunkToTodos).length,
          orphan_hunks: orphanHunks.length,
          total_todos: (this.todos || []).length,
          linked_todos: linkedTodos,
          unlinked_revised_todos: unlinkedRevised.length,
        },
      };
    },

    ensureSelectedBaselineOption() {
      if (!this.selectedBaselineKey.startsWith("git:")) return;
      const ref = this.selectedBaselineKey.slice(4);
      const exists = (this.baselines.git || []).some((b) => b.ref === ref);
      if (!exists && ref) {
        this.baselines.git = [{ type: "git", ref, kind: "custom", label: `指定基准: ${ref}` }, ...(this.baselines.git || [])];
      }
    },

    baselineGitGroupLabel() {
      if (this.includeAllGitCommits) return "Git 全仓库历史 (Tag / Commit)";
      if (this.baselines.meta?.relocated) return "Git 历史 (含目录迁移前记录)";
      return "Git 历史 (Tag / Commit)";
    },

    applyTodoDoc(doc) {
      this.todos = doc.items || [];
      this.manuscriptEngine = doc.engine || "auto";
      const bl = doc.active_baseline;
      this.selectedBaselineKey = bl && bl.type && bl.ref ? `${bl.type}:${bl.ref}` : "";
      this._recomputeLocalLinkage();
    },

    openImportModal() {
      this.workspaceInputPath = "";
      this.workspaceCustomName = "";
      this.showWorkspaceModal = true;
    },

    syncSuggestedName() {
      const raw = this.workspaceInputPath.trim().replace(/[/\\]+$/, "");
      if (!raw) return;
      if (!this.workspaceCustomName.trim()) {
        this.workspaceCustomName = raw.split(/[/\\]/).pop() || raw;
      }
    },

    async pickImportFolder() {
      try {
        const res = await apiJson("/api/workspace/pick-path", { method: "POST" });
        if (!res.cancelled && res.path) {
          this.workspaceInputPath = res.path;
          this.workspaceCustomName = res.suggested_name || "";
        }
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async confirmImportWorkspace() {
      await this.openWorkspacePath(this.workspaceInputPath, this.workspaceCustomName);
    },

    async openWorkspacePath(path, customName = "") {
      if (!path || !path.trim()) return;
      try {
        const res = await apiJson("/api/workspace/open", {
          method: "POST",
          body: JSON.stringify({ path: path.trim(), name: customName.trim() }),
        });
        this.showWorkspaceModal = false;
        this.applyWorkspace(res);
        if (this.activeManuscript) await this.loadManuscriptState(this.activeManuscript);
      } catch (err) {
        this.showToast(`打开失败: ${err.message}`);
      }
    },

    async openDemoWorkspace() {
      try {
        const res = await apiJson("/api/workspace/demo", { method: "POST" });
        this.showWorkspaceModal = false;
        this.applyWorkspace(res);
        if (this.activeManuscript) await this.loadManuscriptState(this.activeManuscript);
        this.showToast("已加载示例返修工程");
      } catch (err) {
        this.showToast(`加载示例失败: ${err.message}`);
      }
    },

    openCompanionModal() {
      this.companionForm = { template: "title_page", filename: "title_page.tex" };
      this.showCompanionModal = true;
    },

    onCompanionTemplateChange() {
      this.companionForm.filename = COMPANION_DEFAULTS[this.companionForm.template] || "companion.tex";
    },

    async createCompanion() {
      if (!this.activeManuscript) return;
      try {
        const res = await apiJson(`/api/companions?manuscript=${encodeURIComponent(this.activeManuscript)}`, {
          method: "POST",
          body: JSON.stringify(this.companionForm),
        });
        this.workspace = res.workspace;
        this.showCompanionModal = false;
        this.showToast(`已创建 ${res.created.name}`);
        await this.selectCompanion(res.created);
      } catch (err) {
        this.showToast(`创建失败: ${err.message}`);
      }
    },

    async selectCompanion(comp) {
      this.activeDocTarget = { type: "companion", ...comp };
      this.companionViewMode = comp.compilable ? "pdf" : "source";
      await this.loadCompanionContent(comp.name);
      if (comp.compilable) {
        await this.renderCompanionPdf(false);
      }
    },

    async loadCompanionContent(filename) {
      const data = await apiJson(
        `/api/companions/content?manuscript=${encodeURIComponent(this.activeManuscript)}&file=${encodeURIComponent(filename)}`,
      );
      this.companionData = data;
    },

    async switchCompanionViewMode(mode) {
      this.companionViewMode = mode;
      if (mode === "source") {
        await this.loadCompanionContent(this.activeDocTarget.name);
      } else {
        await this.renderCompanionPdf(true);
      }
    },

    hasCompanionPdf() {
      const map = this.compileStatus.companion_pdfs || {};
      return Boolean(map[this.activeDocTarget.name]);
    },

    async renderCompanionPdf(preserveScroll, forceReload = false) {
      const container = document.getElementById("companion-pdf-container");
      if (!container || !this.hasCompanionPdf()) {
        if (container) container.innerHTML = "";
        this.totalPages = 0;
        return;
      }
      const token = ++this._renderToken;
      const ms = this.activeManuscript;
      const file = this.activeDocTarget.name;
      const cacheKey = `companion:${ms}:${file}`;
      const url = `/api/pdf/companion?manuscript=${encodeURIComponent(ms)}&file=${encodeURIComponent(file)}`;
      await this._renderCachedPdfInto(cacheKey, url, container, token, true, forceReload, false, preserveScroll);
    },

    viewerTitleText() {
      if (this.activeDocTarget.type === "companion") {
        return `${this.activeDocTarget.role} (${this.activeDocTarget.name})`;
      }
      return {
        diff: "修订对比视图 (Diff)",
        clean: "净版预览 (Clean)",
        split: "双栏同步对照",
        bilingual: "中英逐段对照与标准中文稿",
        insights: "论文全生命周期透视洞察",
      }[this.viewMode] || "PDF 预览";
    },

    viewerSubText() {
      if (this.activeDocTarget.type === "companion") {
        return `${this.activeManuscript} · 附属文档`;
      }
      return this.activeManuscript + (this.selectedBaselineKey ? ` · 基准: ${this.selectedBaselineKey}` : " · 无对比基准");
    },

    parseBaselineKey() {
      if (!this.selectedBaselineKey) return null;
      const idx = this.selectedBaselineKey.indexOf(":");
      return {
        type: this.selectedBaselineKey.slice(0, idx),
        ref: this.selectedBaselineKey.slice(idx + 1),
      };
    },

    async onBaselineChanged() {
      if (!this.activeManuscript) return;
      if (this.selectedBaselineKey === "__action:toggle_all__") {
        this.selectedBaselineKey = this._lastValidBaselineKey;
        await this.toggleAllGitCommits();
        return;
      }
      if (this.selectedBaselineKey === "__action:custom_ref__") {
        this.selectedBaselineKey = this._lastValidBaselineKey;
        this.customGitRef = "";
        this.showCustomRefModal = true;
        return;
      }
      this._lastValidBaselineKey = this.selectedBaselineKey;
      await apiJson(`/api/baseline?manuscript=${encodeURIComponent(this.activeManuscript)}`, {
        method: "PUT",
        body: JSON.stringify({ active_baseline: this.parseBaselineKey(), engine: this.manuscriptEngine }),
      });
    },

    async toggleAllGitCommits() {
      if (!this.activeManuscript) return;
      this.includeAllGitCommits = !this.includeAllGitCommits;
      const allFlag = this.includeAllGitCommits ? "&all_commits=1" : "";
      const res = await apiJson(`/api/baselines?manuscript=${encodeURIComponent(this.activeManuscript)}${allFlag}`);
      this.baselines = res;
      this.ensureSelectedBaselineOption();
      const count = (res.git || []).length;
      this.showToast(this.includeAllGitCommits ? `已加载全仓库提交 (${count} 项)` : `已切换为本稿件相关提交 (${count} 项)`);
    },

    async applyCustomGitRef() {
      const ref = this.customGitRef.trim();
      if (!this.activeManuscript || !ref || this.isVerifyingRef) return;
      this.isVerifyingRef = true;
      try {
        const res = await apiJson(
          `/api/baselines/verify?manuscript=${encodeURIComponent(this.activeManuscript)}&ref=${encodeURIComponent(ref)}`,
        );
        const item = res.baseline;
        const list = this.baselines.git || [];
        if (!list.some((b) => b.ref === item.ref)) {
          this.baselines.git = [item, ...list];
        }
        const nextKey = `git:${item.ref}`;
        this.showCustomRefModal = false;
        this._lastValidBaselineKey = nextKey;
        this.$nextTick(async () => {
          this.selectedBaselineKey = nextKey;
          await apiJson(`/api/baseline?manuscript=${encodeURIComponent(this.activeManuscript)}`, {
            method: "PUT",
            body: JSON.stringify({ active_baseline: { type: "git", ref: item.ref }, engine: this.manuscriptEngine }),
          });
        });
        this.showToast(`已设置对比基准: ${item.ref}`);
      } catch (err) {
        this.showToast(`验证失败: ${err.message}`);
      } finally {
        this.isVerifyingRef = false;
      }
    },

    async onEngineChanged() {
      if (!this.activeManuscript) return;
      await apiJson(`/api/baseline?manuscript=${encodeURIComponent(this.activeManuscript)}`, {
        method: "PUT",
        body: JSON.stringify({ engine: this.manuscriptEngine }),
      });
    },

    async loadSettings() {
      const data = await apiJson("/api/settings");
      this.appVersion = data.app_version || "1.2.1";
      this.settings = data.compiler;
      this.isDesktopShell = Boolean(data.desktop_shell);
      this.closeAction = data.close_action || "ask";
      this.autoStart = Boolean(data.auto_start);
      this.autoStartSupported = data.auto_start_supported !== false;
      this.autoCheckUpdate = data.auto_check_update !== false;
      if (data.updater) this.updaterStatus = { ...this.updaterStatus, ...data.updater };
      if (data.features) this.features = data.features;
      if (data.active_workbench) this.activeWorkbench = data.active_workbench;
      if (Array.isArray(data.patent_alerts)) this.patentAlerts = data.patent_alerts;
    },

    isPaperEnabled() {
      return Boolean(this.features?.enabled?.paper);
    },

    isPatentEnabled() {
      return Boolean(this.features?.enabled?.patent);
    },

    hasBothWorkbenches() {
      return this.isPaperEnabled() && this.isPatentEnabled();
    },

    canDisableModule(mod) {
      if (!this.features?.installed?.[mod]) return false;
      const other = mod === "paper" ? "patent" : "paper";
      return Boolean(this.features?.enabled?.[other]);
    },

    async toggleModulePref(mod, nextVal) {
      try {
        const res = await apiJson("/api/settings/modules", {
          method: "PUT",
          body: JSON.stringify({ [mod]: Boolean(nextVal) }),
        });
        if (res.features) this.features = res.features;
        const nextWb = res.active_workbench || this.activeWorkbench;
        const switched = nextWb !== this.activeWorkbench;
        this.activeWorkbench = nextWb;
        if (switched) {
          this.showCompilerModal = false;
          this.showPatentSettingsModal = false;
          if (nextWb === "patent") {
            await this.loadPatentState();
          } else {
            await this.loadWorkspace();
          }
        } else if (nextVal) {
          if (mod === "paper") await this.loadWorkspace();
          if (mod === "patent") await this.loadPatentState();
        }
        const label = mod === "paper" ? "论文管理工作台" : "专利管理工作台";
        this.showToast(`${label}已${nextVal ? "启用" : "隐藏"}`);
      } catch (err) {
        this.showToast(err.message);
      }
    },

    openUpdateModal() {
      this.showUpdateModal = true;
    },

    async checkForUpdates(silent = false) {
      if (!silent) {
        this.updaterStatus = { ...this.updaterStatus, state: "checking", error: "", message: "正在检查新版本..." };
      }
      try {
        const res = await apiJson("/api/updater/check", {
          method: "POST",
          body: JSON.stringify({ async_run: false }),
        });
        this.updaterStatus = { ...this.updaterStatus, ...res };
        if (!silent) {
          if (res.has_update) {
            this.showUpdateModal = true;
            this.showToast(`发现新版本 v${res.latest_version}`);
          } else if (res.error) {
            this.showToast(res.error);
          } else {
            this.showToast(`当前已是最新版本 v${this.appVersion}`);
          }
        }
      } catch (err) {
        if (!silent) {
          this.showToast(`检查更新失败: ${err.message}`);
        }
      }
    },

    async startUpdateDownload() {
      try {
        const res = await apiJson("/api/updater/download", {
          method: "POST",
          body: JSON.stringify({}),
        });
        this.updaterStatus = { ...this.updaterStatus, ...res };
      } catch (err) {
        this.showToast(`下载更新失败: ${err.message}`);
      }
    },

    async installDownloadedUpdate(silent = true) {
      try {
        const res = await apiJson("/api/updater/install", {
          method: "POST",
          body: JSON.stringify({ silent: Boolean(silent) }),
        });
        this.updaterStatus = { ...this.updaterStatus, ...res };
        this.showToast("正在启动更新安装程序，软件将自动重启...");
      } catch (err) {
        this.showToast(`启动安装程序失败: ${err.message}`);
      }
    },

    async toggleAutoCheckUpdate(val) {
      try {
        const res = await apiJson("/api/settings/updater", {
          method: "PUT",
          body: JSON.stringify({ auto_check_update: Boolean(val) }),
        });
        this.autoCheckUpdate = Boolean(res.auto_check_update);
        this.showToast(this.autoCheckUpdate ? "已开启启动时自动检查更新" : "已关闭启动时自动检查更新");
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async toggleAutoStart(val) {
      try {
        const res = await apiJson("/api/settings/autostart", {
          method: "PUT",
          body: JSON.stringify({ auto_start: Boolean(val) }),
        });
        this.autoStart = Boolean(res.auto_start);
        this.showToast(res.message || (this.autoStart ? "已开启开机自动启动" : "已关闭开机自动启动"));
      } catch (err) {
        await this.loadSettings().catch(() => {});
        this.showToast(err.message);
      }
    },

    openExternalUrl(url) {
      if (!url) return;
      window.open(url, "_blank", "noopener,noreferrer");
    },

    async openResearchDocModal(docKey = "master_design") {
      if (!this.workspace.project_root) {
        this.showToast("请先打开科研/论文工程目录");
        return;
      }
      this.showResearchDocModal = true;
      await this.loadResearchDoc(docKey || "master_design");
    },

    async loadResearchDoc(docKey = "master_design") {
      this.researchDocLoading = true;
      try {
        const doc = await apiJson(`/api/research-docs?key=${encodeURIComponent(docKey)}`);
        this.researchDocCurrent = doc;
        this.researchDocDraft = doc.exists ? (doc.content || "") : (doc.template || "");
        this.researchDocDirty = false;
      } catch (err) {
        this.showToast(`读取科研文档失败: ${err.message}`);
      } finally {
        this.researchDocLoading = false;
      }
    },

    async refreshCurrentResearchDoc() {
      const key = this.researchDocCurrent?.key || "master_design";
      await this.loadResearchDoc(key);
      await this.refreshResearchDocsList(false);
      this.showToast(`已读取最新 ${this.researchDocCurrent?.filename || key}`);
    },

    async refreshResearchDocsList(notify = true) {
      if (!this.workspace.project_root) return;
      try {
        const res = await apiJson("/api/research-docs");
        const list = res.research_docs || res.docs;
        if (Array.isArray(list)) {
          this.workspace.research_docs = list;
        }
        if (this.viewMode === "insights") {
          await this.loadPaperInsights();
        }
        if (notify) this.showToast("已刷新 docs/ 三文档状态");
      } catch (err) {
        if (notify) this.showToast(`刷新失败: ${err.message}`);
      }
    },

    async initResearchDocTemplate() {
      const key = this.researchDocCurrent?.key || "master_design";
      this.researchDocSaving = true;
      try {
        const res = await apiJson("/api/research-docs", {
          method: "PUT",
          body: JSON.stringify({ key, init_template: true }),
        });
        if (res.doc) {
          this.researchDocCurrent = res.doc;
          this.researchDocDraft = res.doc.content || "";
        }
        this.researchDocDirty = false;
        if (Array.isArray(res.research_docs)) {
          this.workspace.research_docs = res.research_docs;
        }
        this.showToast(`已按规范初始化 ${res.doc?.rel_path || key}`);
      } catch (err) {
        this.showToast(`初始化失败: ${err.message}`);
      } finally {
        this.researchDocSaving = false;
      }
    },

    async saveResearchDoc() {
      const key = this.researchDocCurrent?.key || "master_design";
      this.researchDocSaving = true;
      try {
        const res = await apiJson("/api/research-docs", {
          method: "PUT",
          body: JSON.stringify({ key, content: this.researchDocDraft }),
        });
        if (res.doc) {
          this.researchDocCurrent = res.doc;
          this.researchDocDraft = res.doc.content || "";
        }
        this.researchDocDirty = false;
        if (Array.isArray(res.research_docs)) {
          this.workspace.research_docs = res.research_docs;
        }
        if (this.viewMode === "insights") {
          await this.loadPaperInsights();
        }
        this.showToast(`已保存 ${res.doc?.rel_path || key}`);
      } catch (err) {
        this.showToast(`保存失败: ${err.message}`);
      } finally {
        this.researchDocSaving = false;
      }
    },

    async toggleAutoCompile(enabled) {
      const res = await apiJson("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ auto_compile: enabled }),
      });
      this.settings = res.compiler;
      this.showToast(enabled ? "已开启自动编译" : "已关闭自动编译");
    },

    async openCompilerModal(tab = "config") {
      this.compilerForm = { ...this.settings };
      this.compilerTab = tab;
      this.showCompilerModal = true;
      await Promise.all([this.probeToolchain(), this.scanLocalTex(false)]);
    },

    async openTexInstallTab() {
      this.compilerTab = "install";
      await this.scanLocalTex(false);
      const st = await apiJson("/api/settings/compiler/install/status");
      this.texInstallStatus = st;
    },

    async scanLocalTex(notify = false) {
      const res = await apiJson("/api/settings/compiler/scan");
      this.discoveredTexDirs = res.installations || [];
      this.texMirrors = res.mirrors || {};
      if (notify) {
        if (this.discoveredTexDirs.length > 0 && !this.compilerForm.tex_bin_dir) {
          this.compilerForm.tex_bin_dir = this.discoveredTexDirs[0].bin_dir;
          await this.probeToolchain();
        }
        this.showToast(
          this.discoveredTexDirs.length > 0
            ? `发现 ${this.discoveredTexDirs.length} 个本机 TeX 发行版`
            : "未在本机常见目录发现 MiKTeX / TeX Live，可点击安装标签页一键部署",
        );
      }
    },

    async selectDiscoveredTex(inst) {
      this.compilerForm.tex_bin_dir = inst.bin_dir;
      await this.probeToolchain();
      this.showToast(`已填入 ${inst.distro} 路径`);
    },

    async runTexInstall(action, options = {}) {
      try {
        const res = await apiJson("/api/settings/compiler/install", {
          method: "POST",
          body: JSON.stringify({ action, options }),
        });
        this.texInstallStatus = res;
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async cancelTexInstall() {
      const res = await apiJson("/api/settings/compiler/install/cancel", { method: "POST" });
      this.texInstallStatus = res;
    },

    async probeToolchain() {
      const q = new URLSearchParams({
        tex_bin_dir: this.compilerForm.tex_bin_dir || "",
        perl_path: this.compilerForm.perl_path || "",
      });
      const res = await apiJson(`/api/settings/compiler/check?${q.toString()}`);
      this.toolchain = res.tools || {};
    },

    async browseCompilerDir(field) {
      try {
        const res = await apiJson("/api/settings/select-dir", { method: "POST" });
        if (res.path) {
          this.compilerForm[field] = res.path;
          await this.probeToolchain();
        }
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async saveCompilerSettings() {
      const res = await apiJson("/api/settings", {
        method: "PUT",
        body: JSON.stringify(this.compilerForm),
      });
      this.settings = res.compiler;
      this.showCompilerModal = false;
      this.showToast("编译器配置已保存");
    },

    async triggerCompile() {
      if (!this.activeManuscript || this.isCompiling()) return;
      this.isTriggeringCompile = true;
      const targetTex = this.activeDocTarget.type === "companion" ? this.activeDocTarget.name : "";
      try {
        const st = await apiJson("/api/compile", {
          method: "POST",
          body: JSON.stringify({
            manuscript: this.activeManuscript,
            baseline: this.parseBaselineKey(),
            engine: this.manuscriptEngine,
            target_tex: targetTex,
          }),
        });
        this.compileStatus = st;
      } catch (err) {
        this.isTriggeringCompile = false;
        this.showToast(`触发编译失败: ${err.message}`);
      }
    },

    statusBadgeClass() {
      if (this.isCompiling()) return "compiling";
      if (this.compileStatus.state === "error") return "error";
      if (this.compileStatus.dirty) return "dirty";
      if (this.compileStatus.state === "success") return "success";
      return "idle";
    },

    statusLabel() {
      if (this.isCompiling()) return "编译中...";
      if (this.compileStatus.state === "error") return "编译失败";
      if (this.compileStatus.dirty) return "源码已变更";
      if (this.compileStatus.state === "success") return `已就绪 (${this.compileStatus.engine || "TeX"})`;
      return "待编译";
    },

    reviewers() {
      const set = new Set(this.todos.map((t) => t.reviewer).filter(Boolean));
      return Array.from(set);
    },

    filteredTodos() {
      return this.todos.filter((t) => {
        if (this.reviewerFilter !== "ALL" && t.reviewer !== this.reviewerFilter) return false;
        if (this.statusFilter !== "ALL" && t.status !== this.statusFilter) return false;
        return true;
      });
    },

    todosVerifiedCount() {
      return this.todos.filter((t) => t.status === "verified").length;
    },

    todoProgressPercent() {
      if (!this.todos.length) return 0;
      return Math.round((this.todosVerifiedCount() / this.todos.length) * 100);
    },

    todoProgressText() {
      return `${this.todosVerifiedCount()} / ${this.todos.length} 已核验`;
    },

    statusText(st) {
      return { pending: "待修改", agent_done: "AI已改待核", verified: "已核验" }[st] || st;
    },

    formatTime(iso) {
      if (!iso) return "";
      return iso.replace("T", " ").replace("Z", "");
    },

    async cycleTodoStatus(item) {
      const next = STATUS_CYCLE[(STATUS_CYCLE.indexOf(item.status) + 1) % STATUS_CYCLE.length];
      const doc = await apiJson(
        `/api/todos/${encodeURIComponent(item.id)}?manuscript=${encodeURIComponent(this.activeManuscript)}`,
        { method: "PATCH", body: JSON.stringify({ status: next }) },
      );
      this.applyTodoDoc(doc);
    },

    openTodoModal(item = null) {
      if (item) {
        this.todoForm = { isEdit: true, ...item };
        this.showAdvancedTodoFields = true;
      } else {
        this.todoForm = {
          isEdit: false,
          id: "",
          reviewer: this.reviewerFilter === "ALL" ? "Reviewer #1" : this.reviewerFilter,
          summary: "",
          target_location: "",
          status: "pending",
          response_draft: "",
        };
        this.showAdvancedTodoFields = false;
      }
      this.showTodoModal = true;
    },

    async saveTodo() {
      const ms = encodeURIComponent(this.activeManuscript);
      try {
        let doc;
        if (this.todoForm.isEdit) {
          doc = await apiJson(`/api/todos/${encodeURIComponent(this.todoForm.id)}?manuscript=${ms}`, {
            method: "PATCH",
            body: JSON.stringify(this.todoForm),
          });
        } else {
          doc = await apiJson(`/api/todos?manuscript=${ms}`, {
            method: "POST",
            body: JSON.stringify(this.todoForm),
          });
        }
        this.applyTodoDoc(doc);
        this.showTodoModal = false;
      } catch (err) {
        this.showToast(`保存失败: ${err.message}`);
      }
    },

    requestDeleteTodo(item, ev) {
      this.askInlineConfirm(ev, async () => {
        const doc = await apiJson(
          `/api/todos/${encodeURIComponent(item.id)}?manuscript=${encodeURIComponent(this.activeManuscript)}`,
          { method: "DELETE" },
        );
        this.applyTodoDoc(doc);
        this.showToast(`已删除 ${item.id}`);
      });
    },

    openHelpModal(tab = "init") {
      this.helpTab = tab;
      this.showHelpModal = true;
    },

    openAiTodoPopover(toggle = false) {
      this.cancelCloseAiTodoPopover();
      this.showAiTodoPopover = toggle ? !this.showAiTodoPopover : true;
    },

    scheduleCloseAiTodoPopover() {
      this.cancelCloseAiTodoPopover();
      this._popoverTimer = setTimeout(() => {
        this.showAiTodoPopover = false;
      }, 220);
    },

    cancelCloseAiTodoPopover() {
      if (this._popoverTimer) {
        clearTimeout(this._popoverTimer);
        this._popoverTimer = null;
      }
    },

    activeManuscriptPath() {
      const found = (this.workspace.manuscripts || []).find((m) => m.name === this.activeManuscript);
      return found ? found.path : "<稿件目录>";
    },

    folderInitPrompt() {
      const root = this.workspace.project_root || "<你的科研项目根目录>";
      return `请按照 research-docs-workflow 规范，帮我将当前项目（${root}）初始化/整理为 Rebuttal Sidecar 标准科研文档与手稿目录结构（兼容三文档法、扁平化 LaTeX 布局、版本对比与返修管理）：

1. 目录结构规范：
   - docs/
     ├── master_design.md                      （主文档：Why 动机 / How 方法 / Expected Outcomes 目标）
     ├── claims_ledger.md                      （台账：核心创新点与实验证据映射表）
     ├── todo.md                               （待办：每轮实验/AI 对话后的结论与问题追踪）
     └── manuscripts/
         ├── latex_templates/                  （期刊官方原始 LaTeX 模板，默认写入 .gitignore）
         ├── _archive/<v1_submitted>/          （可选：保存一版投稿快照，与 Git Tag/Commit 共同作为 Diff 基准）
         └── <JournalAbbr>_manuscript/         （例如 IPM_manuscript/，每次投稿/转投独立目录，二次重投可用 _r2 后缀）
             ├── main.tex                      （主稿入口，含 \\documentclass；建议将 .tex / .bib / .cls / .bst 扁平放于稿件根目录，也兼容已有 sections/*.tex）
             ├── refs.bib                      （参考文献库）
             ├── figures/                      （导出成品图：LaTeX 优先矢量 PDF，Word 期刊用 PNG/SVG）
             ├── figure_edit/                  （可编辑源图 .pptx / .svg / .drawio，其中 .pptx 默认不入库）
             ├── datas/                        （论文原始/处理后数据 + 必须附带 datas/README.md 说明数据来源与预处理链）
             ├── title_page.tex                （可选附属文档：作者/单位/致谢/CRediT，含独立 \\documentclass）
             ├── highlights.tex                （可选附属文档：投稿亮点，3~5 条且每条 ≤ 85 字符）
             ├── cover_letter.tex              （可选附属文档：致编辑信）
             └── .rebuttal_todo.json           （审稿意见跟踪与 Diff 锚点文件）
2. .gitignore 与 Git 历史约束：
   - 在根目录 .gitignore 中屏蔽 \`docs/manuscripts/latex_templates/\`、\`docs/manuscripts/**/figure_edit/*.pptx\` 以及 \`*.aux\`/\`*.log\`/\`*.synctex.gz\` 等 LaTeX 编译产物，切勿屏蔽活跃稿件目录；
   - 严禁创建 \`*_old.md\`、\`*_v2.md\`、\`*_final.md\` 副本文件，历史版本统一依赖 Git；三文档变更请单独提交 Commit（如 \`docs: update claims ledger and todo\`）；
   - 对 Git 已跟踪文件迁移优先使用 \`git mv\` 保留历史，保证 main.tex 与附属 .tex 均可独立编译，整理完成后汇报最终目录树。`;
    },

    companionsInitPrompt() {
      const msPath = this.activeManuscriptPath();
      return `请读取当前稿件目录（${msPath}）下的 main.tex 及同级/子目录 .tex 源码，帮我生成/完善以下独立可编译的投稿附属文档（与主稿同级放置，Rebuttal Sidecar 左侧树会自动识别并支持单独编译与字数检查）：

1. ${msPath}\\title_page.tex（独立 \\documentclass）：
   - 包含完整论文标题、作者姓名、单位、通讯作者邮箱、Acknowledgments 与 CRediT Authorship Contribution Statement（便于双盲投稿时与匿名主稿分离）。
2. ${msPath}\\highlights.tex（独立 \\documentclass）：
   - 使用 \\begin{itemize} ... \\end{itemize} 列出 3~5 条 \\item，严格控制每条 \\item 文本长度不超过 85 个字符（含空格），突出方法创新与核心实验结论。
3. ${msPath}\\cover_letter.tex（独立 \\documentclass）：
   - 包含致编辑的投稿/返修说明信，简述本文贡献、主要修改点及利益冲突声明（也可单独拆分为 declaration.tex）。

完成后请保留原有 main.tex 编译不受影响，并告知我已生成的附属文件清单。`;
    },

    todoInitPrompt() {
      const msName = this.activeManuscript || "main_manuscript";
      const msPath = this.activeManuscriptPath();
      return `请读取我提供的审稿意见以及当前论文目录（${msPath}）下的 .tex 源码，按以下规范初始化/更新该稿件的返修任务文件：

1. 目标保存路径（必须严格写入此路径）：
   ${msPath}\\.rebuttal_todo.json
2. JSON 数据格式规范：
   {
     "manuscript": "${msName}",
     "active_baseline": null,
     "engine": "auto",
     "items": [
       {
         "id": "R1-C1",
         "reviewer": "Reviewer #1",
         "summary": "简明概括该条审稿意见的核心要求",
         "target_location": "Section 3.2 (sections/method.tex, 第2段), Page 4",
         "status": "pending",
         "response_draft": "",
         "updated_at": "2026-11-26T15:00:00Z"
       }
     ]
   }
3. 段落关联与状态规则：
   - 必须检索论文 .tex 文件，把每条意见尽可能精确落实到具体章节、子文件与段落/公式/图表（写入 target_location，如包含 Page N 界面可直接跳页）；
   - 新录入意见 status 设为 "pending"；当你完成对应 .tex 修改并撰写 response_draft 后，再将 status 更新为 "agent_done"；
   - 仅修改 .rebuttal_todo.json，无需手工编译，Rebuttal Sidecar 会自动实时同步看板。`;
    },

    async copyAiPrompt(text, tag) {
      try {
        await navigator.clipboard.writeText(text);
        this.aiCopyTag = tag;
        this.showToast("提示词已复制到剪贴板");
        setTimeout(() => {
          if (this.aiCopyTag === tag) this.aiCopyTag = "";
        }, 1800);
      } catch {
        this.showToast("复制失败，请手动选中文本框复制");
      }
    },

    async openExportModal() {
      this.showExportModal = true;
      await this.loadExport(this.exportFormat);
    },

    async loadExport(fmt) {
      this.exportFormat = fmt;
      const refsFlag = this.exportIncludeDiffRefs ? "1" : "0";
      const pmParam = this.exportIncludeDiffRefs && Object.keys(this.hunkPageMap || {}).length > 0
        ? `&page_map=${encodeURIComponent(JSON.stringify(this.hunkPageMap))}`
        : "";
      const res = await apiJson(
        `/api/todos/export?manuscript=${encodeURIComponent(this.activeManuscript)}&format=${fmt}&include_diff_refs=${refsFlag}${pmParam}`,
      );
      this.exportContent = res.content || "";
    },

    async copyExport() {
      await navigator.clipboard.writeText(this.exportContent);
      this.copyFeedback = "已复制";
      setTimeout(() => (this.copyFeedback = ""), 1500);
    },

    async downloadExport() {
      const ext = this.exportFormat === "tex" ? "tex" : "md";
      if (this.isDesktopShell) {
        try {
          const res = await apiJson("/api/todos/export/save", {
            method: "POST",
            body: JSON.stringify({
              manuscript: this.activeManuscript,
              format: ext,
              include_diff_refs: this.exportIncludeDiffRefs,
              page_map: this.hunkPageMap,
              pick_save_path: true,
            }),
          });
          if (!res.cancelled && res.exported_path) {
            this.showToast(`已导出回复信: ${res.exported_path}`, "打开所在目录", res.exported_path);
          }
          return;
        } catch (err) {
          this.showToast(`导出失败: ${err.message}`);
          return;
        }
      }
      const blob = new Blob([this.exportContent], { type: "text/plain;charset=utf-8" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `response_letter_${this.activeManuscript}.${ext}`;
      a.click();
      URL.revokeObjectURL(a.href);
    },

    openHunkLinkModal(todoItem = null) {
      this.hunkLinkTargetTodo = todoItem;
      this.hunkModalMode = todoItem ? "link" : "audit";
      this.hunkLinkSelected = todoItem ? [...(todoItem.linked_hunks || [])] : [];
      this.showHunkLinkModal = true;
    },

    toggleHunkSelection(hunkId) {
      if (this.hunkLinkSelected.includes(hunkId)) {
        this.hunkLinkSelected = this.hunkLinkSelected.filter((x) => x !== hunkId);
      } else {
        this.hunkLinkSelected = [...this.hunkLinkSelected, hunkId];
      }
    },

    async saveTodoHunkLinks() {
      if (!this.hunkLinkTargetTodo) return;
      try {
        const doc = await apiJson(
          `/api/todos/${encodeURIComponent(this.hunkLinkTargetTodo.id)}?manuscript=${encodeURIComponent(this.activeManuscript)}`,
          {
            method: "PATCH",
            body: JSON.stringify({ linked_hunks: this.hunkLinkSelected }),
          },
        );
        this.applyTodoDoc(doc);
        this.showHunkLinkModal = false;
        this.showToast(`已关联 ${this.hunkLinkSelected.length} 处改动到 ${this.hunkLinkTargetTodo.id}`);
      } catch (err) {
        this.showToast(`保存关联失败: ${err.message}`);
      }
    },

    async jumpToHunk(hunkId) {
      const hunk = (this.diffHunks || []).find((h) => h.id === hunkId);
      if (this.activeDocTarget.type !== "main") {
        await this.selectMainManuscript(this.activeManuscript);
      }
      if (this.viewMode !== "diff" && this.viewMode !== "split" && this.compileStatus.has_diff) {
        await this.switchViewMode("diff");
      }
      const pg = this.hunkPageMap?.[hunkId];
      if (pg) {
        this.$nextTick(() => this.goToPage(pg));
        this.showToast(`已定位 [${hunkId}] ${hunk?.section || ""} (第 ${pg} 页)`);
      } else if (hunk) {
        this.showToast(`[${hunkId}] 位于 ${hunk.section} (Diff 源码第 ${hunk.line} 行)`);
      }
    },

    openPaperExportModal() {
      this.showPaperExportModal = true;
    },

    async runPaperExport(kind) {
      if (this.isExportingPaper) return;
      this.isExportingPaper = true;
      try {
        const res = await apiJson("/api/pdf/export", {
          method: "POST",
          body: JSON.stringify({
            manuscript: this.activeManuscript,
            kind,
            annotate_tags: this.paperExportForm.annotate_tags,
            letter_format: this.paperExportForm.letter_format,
            include_diff_refs: this.paperExportForm.include_diff_refs,
            page_map: this.hunkPageMap,
            pick_save_path: this.isDesktopShell,
          }),
        });
        if (res.cancelled) return;
        this.showPaperExportModal = false;
        const target = res.exported_path || "";
        this.showToast(`导出完成: ${target}`, target ? "打开所在目录" : "", target);
      } catch (err) {
        this.showToast(`导出失败: ${err.message}`);
      } finally {
        this.isExportingPaper = false;
      }
    },

    hasCurrentModePdf() {
      if (this.viewMode === "clean") return this.compileStatus.has_clean;
      if (this.viewMode === "diff") return this.compileStatus.has_diff;
      return this.compileStatus.has_clean || this.compileStatus.has_diff;
    },

    pdfEmptyMessage() {
      if (this.viewMode === "diff" && !this.selectedBaselineKey && this.compileStatus.has_clean) {
        return "当前未选择对比基准（处于仅 Clean 模式），请切换至「Clean 净版」查看或在顶部选择历史基准。";
      }
      if (!this.settings.auto_compile) {
        return "当前默认关闭自动编译，点击「立即编译预览」生成 Clean / Diff PDF。";
      }
      return "尚未编译当前稿件。";
    },

    isPdfViewMode() {
      return this.viewMode === "diff" || this.viewMode === "clean" || this.viewMode === "split";
    },

    async switchViewMode(mode) {
      const prevMode = this.viewMode;
      const wasPdf = prevMode === "diff" || prevMode === "clean" || prevMode === "split";
      const prevLayout = prevMode === "split" ? "split" : "single";
      const nextLayout = mode === "split" ? "split" : "single";
      if (wasPdf && !this.autoFitPdf) {
        if (prevLayout === "split") this._splitZoomScale = this.zoomScale;
        else this._singleZoomScale = this.zoomScale;
      }

      this.viewMode = mode;
      if (mode === "bilingual") {
        await this.loadBilingualState();
        return;
      }
      if (mode === "insights") {
        await this.loadPaperInsights();
        return;
      }
      await this.$nextTick();
      const layoutChanged = prevLayout !== nextLayout;
      await this.renderCurrentView(true, false, layoutChanged);
    },

    async loadBilingualState(manuscript = this.activeManuscript) {
      if (!manuscript) return;
      this.bilingualLoading = true;
      try {
        this.bilingualState = await apiJson(`/api/bilingual?manuscript=${encodeURIComponent(manuscript)}`);
      } catch (err) {
        this.showToast(`加载中英对照失败: ${err.message}`);
      } finally {
        this.bilingualLoading = false;
      }
    },

    filteredBilingualSegments() {
      const segs = this.bilingualState?.segments || [];
      if (this.bilingualFilter === "all") return segs;
      return segs.filter((s) => s.status === this.bilingualFilter);
    },

    renderBilingualHtml(text, mode = "en", kind = "paragraph") {
      const raw = String(text ?? "");
      if (!raw.trim()) return "";
      const katexReady = Boolean(typeof window !== "undefined" && window.katex);
      const cacheKey = `${mode}|${kind}|${katexReady ? 1 : 0}|${raw}`;
      if (_bilingualHtmlCache.has(cacheKey)) {
        return _bilingualHtmlCache.get(cacheKey);
      }
      const html = renderAcademicText(raw, {
        mode,
        kind,
        katex: katexReady ? window.katex : null,
      });
      if (_bilingualHtmlCache.size >= 800) {
        const firstKey = _bilingualHtmlCache.keys().next().value;
        _bilingualHtmlCache.delete(firstKey);
      }
      _bilingualHtmlCache.set(cacheKey, html);
      return html;
    },

    toggleBilingualEdit(seg) {
      if (this.bilingualEditId === seg.id) {
        this.bilingualEditId = "";
        this.bilingualEditDraft = "";
      } else {
        this.bilingualEditId = seg.id;
        this.bilingualEditDraft = seg.zh_text || "";
      }
    },

    async saveSingleBilingualSegment(segId) {
      try {
        const res = await apiJson("/api/bilingual", {
          method: "PUT",
          body: JSON.stringify({
            manuscript: this.activeManuscript,
            translations: [{ id: segId, zh_text: this.bilingualEditDraft }],
            export_markdown: true,
          }),
        });
        this.bilingualState = res;
        this.bilingualEditId = "";
        this.bilingualEditDraft = "";
        this.showToast(`已保存 ${segId} 并更新标准中文稿 (${res.zh_markdown_rel})`);
      } catch (err) {
        this.showToast(`保存译文失败: ${err.message}`);
      }
    },

    copyBilingualPrompt() {
      const ms = this.activeManuscript || "main";
      const prompt = `请使用 Rebuttal Sidecar MCP 工具为当前活跃论文稿件「${ms}」生成完整、准确的标准学术中文稿并同步至中英对照视图：\n1. 分批调用 get_bilingual_segments(manuscript="${ms}", only_untranslated=true, limit=30) 读取待翻译或英文已修改的段落；\n2. 保持学术术语准确、保留行内公式 $...$ 与 \\cite{} 引用标记；\n3. 每翻译完一批，立即调用 save_bilingual_translation(manuscript="${ms}", translations=[{"id": "...", "zh_text": "..."}], export_markdown=true) 写回。\n完成后汇报已同步段落数与导出的标准中文 Markdown 文件路径。`;
      this.copyAiPrompt(prompt, "bilingual");
    },

    async exportBilingualFile(mode = "zh_only") {
      try {
        const res = await apiJson("/api/bilingual/export", {
          method: "POST",
          body: JSON.stringify({ manuscript: this.activeManuscript, mode, pick_save_path: this.isDesktopShell }),
        });
        if (res.cancelled) return;
        this.showToast(`已导出 ${mode === "side_by_side" ? "中英对照" : "标准中文"} Markdown`, "打开所在目录", res.exported_path);
      } catch (err) {
        this.showToast(`导出失败: ${err.message}`);
      }
    },

    async loadPaperInsights(manuscript = this.activeManuscript) {
      if (!manuscript) return;
      this.insightsLoading = true;
      try {
        this.paperInsights = await apiJson(`/api/paper/insights?manuscript=${encodeURIComponent(manuscript)}`);
        const todos = this.paperInsights?.rebuttal_lens?.todos || [];
        if (todos.length > 0 && !todos.some((t) => t.id === this.insightsSelectedTodoId)) {
          this.insightsSelectedTodoId = todos[0].id;
        }
      } catch (err) {
        this.showToast(`加载透视分析失败: ${err.message}`);
      } finally {
        this.insightsLoading = false;
      }
    },

    selectedLensTodo() {
      const todos = this.paperInsights?.rebuttal_lens?.todos || [];
      return todos.find((t) => t.id === this.insightsSelectedTodoId) || null;
    },

    cockpitScore() {
      const checks = this.paperInsights?.preflight || [];
      if (!checks.length) return 0;
      const pts = checks.reduce((acc, c) => acc + (c.status === "pass" ? 1 : c.status === "warn" ? 0.5 : 0), 0);
      return Math.round((pts / checks.length) * 100);
    },

    cockpitRingColor() {
      const sc = this.cockpitScore();
      if (sc >= 85) return "#34d399";
      if (sc >= 60) return "#fbbf24";
      return "#f87171";
    },

    cockpitRingOffset() {
      const r = 26;
      const c = 2 * Math.PI * r;
      return c * (1 - this.cockpitScore() / 100);
    },

    cockpitPassCount() {
      return (this.paperInsights?.preflight || []).filter((c) => c.status === "pass").length;
    },

    filteredLedgerSections() {
      const sections = this.paperInsights?.docs_board?.ledger?.sections || [];
      const q = (this.boardLedgerSearch || "").trim().toLowerCase();
      const sf = this.boardStrengthFilter || "ALL";
      return sections
        .map((sec) => {
          const items = (sec.items || []).filter((it) => {
            if (sf !== "ALL" && String(it.strength || "").trim() !== sf) return false;
            if (!q) return true;
            const hay = `${it.id} ${it.claim} ${it.metric} ${it.source}`.toLowerCase();
            return hay.includes(q);
          });
          return { ...sec, items };
        })
        .filter((sec) => sec.items.length > 0 || (!q && sf === "ALL" && (sec.notes || []).length > 0));
    },

    strengthClass(strength) {
      const s = String(strength || "").trim();
      if (s === "A") return "st-A";
      if (s === "B") return "st-B";
      if (s === "已证") return "st-proved";
      return "st-C";
    },

    milestoneTreeNodes() {
      const evo = this.paperInsights?.evolution || {};
      const gitNodes = (evo.git_milestones || []).map((b) => ({
        key: `git:${b.ref}`,
        type: "git",
        ref: b.ref,
        badge: b.kind === "tag" ? "Tag" : "Commit",
        label: b.label || b.ref,
        date: b.date || "",
      }));
      const archNodes = (evo.archives || []).map((a) => ({
        key: `archive:${a.ref || a.name}`,
        type: "archive",
        ref: a.ref || a.name,
        badge: "归档",
        label: a.label || a.name || a.ref,
        date: "",
      }));
      return [...gitNodes, ...archNodes];
    },

    async selectMilestoneBaseline(node) {
      if (!this.activeManuscript || !node) return;
      try {
        const baselineObj = { type: node.type, ref: node.ref };
        this.selectedBaselineKey = `${node.type}:${node.ref}`;
        this._lastValidBaselineKey = this.selectedBaselineKey;
        await apiJson(`/api/baseline?manuscript=${encodeURIComponent(this.activeManuscript)}`, {
          method: "PUT",
          body: JSON.stringify({ active_baseline: baselineObj, engine: this.manuscriptEngine }),
        });
        this.showToast(`已切换对比基准：${node.label}`);
      } catch (err) {
        this.showToast(`切换基准失败: ${err.message}`);
      }
    },

    async renderPdf(preserveScroll = true, forceReload = false) {
      if (this.activeDocTarget.type === "companion" && this.companionViewMode === "pdf") {
        await this.renderCompanionPdf(preserveScroll, forceReload);
      } else {
        await this.renderCurrentView(preserveScroll, forceReload);
      }
    },

    async renderCurrentView(preserveScroll = false, forceReload = false, layoutChanged = false) {
      if (this.activeDocTarget.type === "main" && !this.isPdfViewMode()) {
        return;
      }
      this._ensurePdfStageObserver();
      const stage = document.getElementById("pdf-stage");
      const maxScroll = stage ? Math.max(1, stage.scrollHeight - stage.clientHeight) : 1;
      const savedRatio = preserveScroll && stage ? stage.scrollTop / maxScroll : 0;
      const token = ++this._renderToken;
      const ms = this.activeManuscript;
      const msEnc = encodeURIComponent(ms);

      if (this.viewMode === "split") {
        const cleanEl = document.getElementById("split-clean-container");
        const diffEl = document.getElementById("split-diff-container");
        const tasks = [];
        if (cleanEl && this.compileStatus.has_clean) {
          tasks.push(
            this._loadCachedPdfDoc(`clean:${ms}`, `/api/pdf/clean?manuscript=${msEnc}`, forceReload).then((entry) => ({
              el: cleanEl,
              entry,
              isDiff: false,
            })),
          );
        } else if (cleanEl) {
          cleanEl.innerHTML = "";
        }
        if (diffEl && this.compileStatus.has_diff) {
          tasks.push(
            this._loadCachedPdfDoc(`diff:${ms}`, `/api/pdf/diff?manuscript=${msEnc}`, forceReload).then((entry) => ({
              el: diffEl,
              entry,
              isDiff: true,
            })),
          );
        } else if (diffEl) {
          diffEl.innerHTML = "";
        }
        if (!tasks.length) {
          this.totalPages = 0;
          return;
        }
        const results = await Promise.allSettled(tasks);
        if (token !== this._renderToken) return;
        let maxPages = 0;
        let refWidth = 0;
        const mounted = [];
        for (const r of results) {
          if (r.status === "fulfilled" && r.value?.entry) {
            maxPages = Math.max(maxPages, r.value.entry.numPages);
            if (!refWidth && r.value.entry.baseWidth) refWidth = r.value.entry.baseWidth;
            mounted.push(r.value);
          }
        }
        this.totalPages = maxPages;
        this.currentPage = maxPages ? Math.max(1, Math.min(this.currentPage || 1, maxPages)) : 1;
        const fit = refWidth > 0 ? this.computeFitWidthScale(refWidth) : null;
        if (this.autoFitPdf && fit) {
          this.zoomScale = fit;
        } else if (layoutChanged) {
          if (typeof this._splitZoomScale === "number") {
            this.zoomScale = this._splitZoomScale;
          } else if (fit) {
            this.zoomScale = fit;
          }
        }
        for (const { el, entry, isDiff } of mounted) {
          this._mountPdfSlots(el, entry, isDiff);
        }
        await this._rasterizeVisibleSlots(token);
        const diffMounted = mounted.find((m) => m.isDiff);
        if (diffMounted) {
          this._scanDiffHunkPages(diffMounted.entry, token);
        }
      } else {
        const container = document.getElementById("single-pdf-container");
        if (!container || !this.hasCurrentModePdf()) {
          if (container) container.innerHTML = "";
          this.totalPages = 0;
          return;
        }
        const kind = this.viewMode === "clean" ? "clean" : "diff";
        await this._renderCachedPdfInto(
          `${kind}:${ms}`,
          `/api/pdf/${kind}?manuscript=${msEnc}`,
          container,
          token,
          true,
          forceReload,
          kind === "diff",
          preserveScroll,
          layoutChanged,
        );
        return;
      }

      if (preserveScroll && stage && token === this._renderToken) {
        requestAnimationFrame(() => {
          const newMax = Math.max(0, stage.scrollHeight - stage.clientHeight);
          stage.scrollTop = savedRatio * newMax;
        });
      }
    },

    async _loadCachedPdfDoc(cacheKey, url, forceReload = false) {
      if (forceReload && _pdfDocCache.has(cacheKey)) {
        const old = _pdfDocCache.get(cacheKey);
        _pdfDocCache.delete(cacheKey);
        if (old?.doc) {
          _activePdfDocs.delete(old.doc);
          old.doc.destroy?.().catch(() => {});
        }
      }
      if (_pdfDocCache.has(cacheKey)) {
        return _pdfDocCache.get(cacheKey);
      }
      this._pdfReleased = false;
      const pdfjsLib = await getPdfJs();
      const worker = getOrCreatePdfWorker(pdfjsLib);
      const bustUrl = `${url}${url.includes("?") ? "&" : "?"}t=${Date.now()}`;
      const doc = await pdfjsLib.getDocument({ url: bustUrl, worker, isEvalSupported: false }).promise;
      _activePdfDocs.add(doc);
      const firstPage = await doc.getPage(1);
      const vp = firstPage.getViewport({ scale: 1 });
      firstPage.cleanup?.();
      const entry = {
        cacheKey,
        doc,
        numPages: doc.numPages,
        baseWidth: vp.width || 595,
        baseHeight: vp.height || 842,
        hunkScanned: false,
      };
      _pdfDocCache.set(cacheKey, entry);
      return entry;
    },

    async _renderCachedPdfInto(cacheKey, url, container, token, updateCounter, forceReload, isDiff, preserveScroll, layoutChanged = false) {
      const stage = document.getElementById("pdf-stage");
      const maxScroll = stage ? Math.max(1, stage.scrollHeight - stage.clientHeight) : 1;
      const savedRatio = preserveScroll && stage ? stage.scrollTop / maxScroll : 0;
      try {
        const entry = await this._loadCachedPdfDoc(cacheKey, url, forceReload);
        if (token !== this._renderToken) return;
        if (updateCounter) {
          this.totalPages = entry.numPages;
          this.currentPage = Math.max(1, Math.min(this.currentPage || 1, entry.numPages));
        }
        const fit = entry.baseWidth > 0 ? this.computeFitWidthScale(entry.baseWidth) : null;
        if (this.autoFitPdf && fit) {
          this.zoomScale = fit;
        } else if (layoutChanged) {
          if (typeof this._singleZoomScale === "number") {
            this.zoomScale = this._singleZoomScale;
          } else if (fit) {
            this.zoomScale = fit;
          }
        }
        this._mountPdfSlots(container, entry, isDiff);
        await this._rasterizeVisibleSlots(token);
        if (isDiff) {
          this._scanDiffHunkPages(entry, token);
        }
        if (preserveScroll && stage && token === this._renderToken) {
          requestAnimationFrame(() => {
            const newMax = Math.max(0, stage.scrollHeight - stage.clientHeight);
            stage.scrollTop = savedRatio * newMax;
          });
        }
      } catch (err) {
        if (token === this._renderToken) {
          container.innerHTML = `<div class="empty-hint">PDF 渲染失败: ${err.message}</div>`;
        }
      }
    },

    _ensurePdfIntersectionObserver() {
      const stage = document.getElementById("pdf-stage");
      if (_pdfIntersectionObserver || typeof IntersectionObserver === "undefined" || !stage) return _pdfIntersectionObserver;
      _pdfIntersectionObserver = new IntersectionObserver(
        (entries) => {
          const scale = this.zoomScale;
          for (const ioEntry of entries) {
            const meta = _pdfSlotMeta.get(ioEntry.target);
            if (!meta) continue;
            meta.visible = ioEntry.isIntersecting;
            if (ioEntry.isIntersecting && (meta.dirty || Math.abs(meta.renderedScale - scale) > 0.005)) {
              this._rasterizeSlot(meta, scale, this._renderToken);
            }
          }
        },
        { root: stage, rootMargin: "550px 0px", threshold: 0.01 },
      );
      return _pdfIntersectionObserver;
    },

    _mountPdfSlots(container, entry, isDiff) {
      const scale = this.zoomScale;
      const w = Math.floor(entry.baseWidth * scale);
      const h = Math.floor(entry.baseHeight * scale);
      const obs = this._ensurePdfIntersectionObserver();
      container.querySelectorAll(".pdf-page-slot").forEach((el) => obs?.unobserve?.(el));

      const frag = document.createDocumentFragment();
      for (let num = 1; num <= entry.numPages; num++) {
        const slot = document.createElement("div");
        slot.className = "pdf-page-slot is-placeholder";
        slot.dataset.page = String(num);
        slot.dataset.label = `第 ${num} 页`;
        slot.style.width = `${w}px`;
        slot.style.height = `${h}px`;

        const canvas = document.createElement("canvas");
        canvas.className = "pdf-page-canvas";
        canvas.dataset.page = String(num);
        canvas.style.width = `${w}px`;
        canvas.style.height = `${h}px`;
        slot.appendChild(canvas);

        _pdfSlotMeta.set(slot, {
          slotEl: slot,
          canvas,
          entry,
          doc: entry.doc,
          pageNum: num,
          isDiff,
          renderedScale: 0,
          dirty: true,
          visible: false,
          renderTask: null,
        });
        frag.appendChild(slot);
      }
      container.innerHTML = "";
      container.appendChild(frag);
      container.querySelectorAll(".pdf-page-slot").forEach((el) => obs?.observe?.(el));
    },

    _isSlotNearViewport(slotEl, marginPx = 550) {
      const stage = document.getElementById("pdf-stage");
      if (!stage || !slotEl) return true;
      const sRect = stage.getBoundingClientRect();
      const elRect = slotEl.getBoundingClientRect();
      return elRect.bottom >= sRect.top - marginPx && elRect.top <= sRect.bottom + marginPx;
    },

    async _rasterizeVisibleSlots(token) {
      const scale = this.zoomScale;
      const slots = [
        ...document.querySelectorAll("#single-pdf-container .pdf-page-slot"),
        ...document.querySelectorAll("#split-clean-container .pdf-page-slot"),
        ...document.querySelectorAll("#split-diff-container .pdf-page-slot"),
        ...document.querySelectorAll("#companion-pdf-container .pdf-page-slot"),
      ];
      const targets = [];
      for (const el of slots) {
        const meta = _pdfSlotMeta.get(el);
        if (!meta) continue;
        if (meta.visible || this._isSlotNearViewport(el, 600)) {
          if (meta.dirty || Math.abs(meta.renderedScale - scale) > 0.005) {
            targets.push(meta);
          }
        }
      }
      await Promise.all(targets.map((meta) => this._rasterizeSlot(meta, scale, token)));
    },

    async _rasterizeSlot(meta, scale, token) {
      if (!meta || !meta.doc || !meta.slotEl?.isConnected) return;
      if (!meta.dirty && Math.abs(meta.renderedScale - scale) <= 0.005) return;
      if (meta.renderTask) {
        try {
          meta.renderTask.cancel();
        } catch {
          // Ignore cancel error
        }
        meta.renderTask = null;
      }

      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      try {
        const page = await meta.doc.getPage(meta.pageNum);
        if (token !== this._renderToken || !meta.slotEl.isConnected) return;
        const viewport = page.getViewport({ scale });
        const cssW = Math.floor(viewport.width);
        const cssH = Math.floor(viewport.height);
        meta.slotEl.style.width = `${cssW}px`;
        meta.slotEl.style.height = `${cssH}px`;

        const canvas = meta.canvas;
        canvas.width = Math.max(1, Math.floor(viewport.width * dpr));
        canvas.height = Math.max(1, Math.floor(viewport.height * dpr));
        canvas.style.width = `${cssW}px`;
        canvas.style.height = `${cssH}px`;

        const ctx = canvas.getContext("2d");
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const task = page.render({ canvasContext: ctx, viewport });
        meta.renderTask = task;
        await task.promise;
        meta.renderTask = null;
        meta.renderedScale = scale;
        meta.dirty = false;
        meta.slotEl.classList.remove("is-placeholder");
        page.cleanup?.();
      } catch (err) {
        if (err?.name !== "RenderingCancelledException") {
          meta.renderTask = null;
        }
      }
    },

    async _scanDiffHunkPages(entry, token) {
      if (!entry || entry.hunkScanned || !entry.doc) return;
      const unmatched = (this.diffHunks || []).filter((h) => h.search_needle && h.search_needle.length >= 8);
      if (!unmatched.length) {
        entry.hunkScanned = true;
        return;
      }
      const matchedPages = {};
      try {
        for (let num = 1; num <= entry.numPages; num++) {
          if (token !== this._renderToken || this._pdfReleased) return;
          if (Object.keys(matchedPages).length >= unmatched.length) break;
          const page = await entry.doc.getPage(num);
          const tc = await page.getTextContent();
          const pageNorm = (tc?.items || []).map((it) => it.str || "").join(" ").replace(/\s+/g, " ").toLowerCase();
          for (const h of unmatched) {
            if (matchedPages[h.id]) continue;
            const needle = h.search_needle.replace(/\s+/g, " ").toLowerCase();
            const shortNeedle = needle.split(" ").slice(0, 4).join(" ");
            if ((needle.length >= 12 && pageNorm.includes(needle.slice(0, 36))) || (shortNeedle.length >= 10 && pageNorm.includes(shortNeedle))) {
              matchedPages[h.id] = num;
            }
          }
          page.cleanup?.();
        }
        entry.hunkScanned = true;
        if (Object.keys(matchedPages).length > 0 && token === this._renderToken) {
          this.hunkPageMap = { ...this.hunkPageMap, ...matchedPages };
        }
      } catch {
        // Ignore text extraction failure on non-text PDFs.
      }
    },

    releasePdfResources() {
      this._pdfReleased = true;
      clearTimeout(this._zoomRasterTimer);
      if (_pdfIntersectionObserver) {
        _pdfIntersectionObserver.disconnect();
        _pdfIntersectionObserver = null;
      }
      for (const entry of _pdfDocCache.values()) {
        if (entry?.doc) {
          _activePdfDocs.delete(entry.doc);
          entry.doc.destroy?.().catch(() => {});
        }
      }
      _pdfDocCache.clear();
      for (const doc of Array.from(_activePdfDocs)) {
        _activePdfDocs.delete(doc);
        doc.destroy?.().catch(() => {});
      }
      for (const id of ["single-pdf-container", "split-clean-container", "split-diff-container", "companion-pdf-container"]) {
        const el = document.getElementById(id);
        if (!el) continue;
        el.querySelectorAll("canvas").forEach((c) => {
          c.width = 0;
          c.height = 0;
        });
        el.innerHTML = "";
      }
      if (_pdfWorker) {
        try {
          _pdfWorker._webWorker?.terminate?.();
          _pdfWorker.destroy?.();
        } catch {
          // Ignore worker cleanup errors.
        }
        _pdfWorker = null;
      }
    },

    _schedulePdfRelease(delayMs) {
      if (this._pdfReleaseTimer) clearTimeout(this._pdfReleaseTimer);
      this._pdfReleaseTimer = setTimeout(() => {
        this._pdfReleaseTimer = null;
        this.releasePdfResources();
      }, delayMs);
    },

    _cancelPdfRelease() {
      if (this._pdfReleaseTimer) {
        clearTimeout(this._pdfReleaseTimer);
        this._pdfReleaseTimer = null;
      }
    },

    _handlePageVisibilityOrMinimize(hiddenOrMinimized) {
      const visible = !hiddenOrMinimized && !document.hidden;
      fetch("/api/lifecycle/visibility", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ visible }),
        keepalive: true,
      }).catch(() => {});
      if (!visible) {
        this._schedulePdfRelease(15000);
        this._scheduleXtermIdleDispose(30000);
      } else {
        this._cancelPdfRelease();
        this._cancelXtermIdleDispose();
        if (this._pdfReleased && this.activeWorkbench === "paper" && this.activeManuscript) {
          this.renderPdf(true, true);
        }
      }
    },

    _getActivePdfPageSlots() {
      if (this.activeDocTarget.type === "companion") {
        return Array.from(document.querySelectorAll("#companion-pdf-container .pdf-page-slot"));
      }
      if (this.viewMode === "split") {
        const diffSlots = Array.from(document.querySelectorAll("#split-diff-container .pdf-page-slot"));
        if (diffSlots.length > 0) return diffSlots;
        return Array.from(document.querySelectorAll("#split-clean-container .pdf-page-slot"));
      }
      return Array.from(document.querySelectorAll("#single-pdf-container .pdf-page-slot"));
    },

    onPdfScroll() {
      const stage = document.getElementById("pdf-stage");
      const slots = this._getActivePdfPageSlots();
      if (!stage || !slots.length) return;
      const stageRect = stage.getBoundingClientRect();
      const targetY = stageRect.top + stageRect.height * 0.3;
      for (const slot of slots) {
        const rect = slot.getBoundingClientRect();
        if (rect.bottom >= targetY) {
          this.currentPage = Number(slot.dataset.page) || 1;
          return;
        }
      }
      const last = slots[slots.length - 1];
      if (last) {
        this.currentPage = Number(last.dataset.page) || 1;
      }
    },

    goToPage(num) {
      const target = Math.max(1, Math.min(this.totalPages || 1, num));
      const stage = document.getElementById("pdf-stage");
      const slots = this._getActivePdfPageSlots();
      const slot = slots.find((s) => Number(s.dataset.page) === target);
      if (slot && stage) {
        const sRect = stage.getBoundingClientRect();
        const elRect = slot.getBoundingClientRect();
        const nextTop = Math.max(0, stage.scrollTop + (elRect.top - sRect.top) - 12);
        stage.scrollTo({ top: nextTop, behavior: "smooth" });
        this.currentPage = target;
      }
    },

    stepPage(delta) {
      this.goToPage((this.currentPage || 1) + delta);
    },

    jumpToLocation(locText) {
      const match = /(?:page|p\.?|页)\s*(\d+)/i.exec(locText || "");
      if (match) {
        this.goToPage(Number(match[1]));
      }
    },

    computeFitWidthScale(explicitBaseWidth = 0) {
      const stage = document.getElementById("pdf-stage");
      if (!stage || stage.clientWidth < 120) return null;
      let baseW = explicitBaseWidth;
      if (!baseW) {
        const firstSlot = this._getActivePdfPageSlots()[0];
        const meta = firstSlot ? _pdfSlotMeta.get(firstSlot) : null;
        baseW = meta?.entry?.baseWidth || 0;
      }
      if (!baseW) return null;
      const avail = Math.max(240, stage.clientWidth - 46);
      const colAvail = (this.activeDocTarget.type === "main" && this.viewMode === "split")
        ? Math.max(180, (avail - 16) / 2)
        : avail;
      return Math.max(0.45, Math.min(3.0, Number((colAvail / baseW).toFixed(2))));
    },

    applyZoomScale(nextScale, opts = {}) {
      const clamped = Math.max(0.45, Math.min(3.0, Number(nextScale.toFixed(2))));
      const prevScale = this.zoomScale || 1;
      const stage = document.getElementById("pdf-stage");
      let savedRatio = 0;
      let anchorOffsetY = 0;
      let prevScrollTop = 0;
      if (stage) {
        prevScrollTop = stage.scrollTop;
        if (typeof opts.anchorClientY === "number") {
          const sRect = stage.getBoundingClientRect();
          anchorOffsetY = Math.max(0, opts.anchorClientY - sRect.top);
        } else {
          const maxS = Math.max(1, stage.scrollHeight - stage.clientHeight);
          savedRatio = stage.scrollTop / maxS;
        }
      }

      this.zoomScale = clamped;

      const allSlots = [
        ...document.querySelectorAll("#single-pdf-container .pdf-page-slot"),
        ...document.querySelectorAll("#split-clean-container .pdf-page-slot"),
        ...document.querySelectorAll("#split-diff-container .pdf-page-slot"),
        ...document.querySelectorAll("#companion-pdf-container .pdf-page-slot"),
      ];
      for (const slot of allSlots) {
        const meta = _pdfSlotMeta.get(slot);
        if (!meta) continue;
        const w = Math.floor(meta.entry.baseWidth * clamped);
        const h = Math.floor(meta.entry.baseHeight * clamped);
        slot.style.width = `${w}px`;
        slot.style.height = `${h}px`;
        meta.canvas.style.width = `${w}px`;
        meta.canvas.style.height = `${h}px`;
        meta.dirty = true;
      }

      if (stage) {
        if (typeof opts.anchorClientY === "number") {
          const ratio = clamped / prevScale;
          stage.scrollTop = Math.max(0, (prevScrollTop + anchorOffsetY) * ratio - anchorOffsetY);
        } else if (opts.preserveScroll !== false) {
          const newMax = Math.max(0, stage.scrollHeight - stage.clientHeight);
          stage.scrollTop = savedRatio * newMax;
        }
      }

      clearTimeout(this._zoomRasterTimer);
      const delay = typeof opts.delayMs === "number" ? opts.delayMs : 130;
      this._zoomRasterTimer = setTimeout(() => {
        this._rasterizeVisibleSlots(this._renderToken);
      }, delay);
    },

    enableAutoFitZoom(delayMs = 80) {
      const fit = this.computeFitWidthScale();
      if (fit && Math.abs(fit - this.zoomScale) >= 0.02) {
        this.applyZoomScale(fit, { preserveScroll: true, delayMs });
      }
    },

    toggleAutoFitPdf() {
      this.autoFitPdf = !this.autoFitPdf;
      writeBoolPref("rs_auto_fit_pdf", this.autoFitPdf);
      if (this.autoFitPdf) {
        this.enableAutoFitZoom(40);
      }
    },

    scheduleAutoFitZoom(delayMs = 90) {
      if (!this.autoFitPdf) return;
      if (this.activeWorkbench !== "paper") return;
      if (this.activeDocTarget.type === "main" && !this.isPdfViewMode()) return;
      if (this.activeDocTarget.type === "companion" && this.companionViewMode !== "pdf") return;
      clearTimeout(this._autoFitTimer);
      this._autoFitTimer = setTimeout(() => {
        this.enableAutoFitZoom(60);
      }, delayMs);
    },

    _ensurePdfStageObserver() {
      const stage = document.getElementById("pdf-stage");
      if (this._pdfStageResizeObserver || typeof ResizeObserver === "undefined" || !stage) return;
      this._lastStageWidth = stage.clientWidth;
      this._pdfStageResizeObserver = new ResizeObserver(() => {
        const w = stage.clientWidth;
        if (w < 120 || Math.abs(w - this._lastStageWidth) <= 4) return;
        this._lastStageWidth = w;
        this.scheduleAutoFitZoom(60);
      });
      this._pdfStageResizeObserver.observe(stage);
    },

    _recordLayoutZoom(scaleVal) {
      if (this.activeDocTarget.type === "main") {
        if (this.viewMode === "split") this._splitZoomScale = scaleVal;
        else if (this.isPdfViewMode()) this._singleZoomScale = scaleVal;
      }
    },

    onPdfWheel(ev) {
      if (!(ev.ctrlKey || ev.metaKey)) return;
      const inPdf = (this.activeDocTarget.type === "main" && this.isPdfViewMode())
        || (this.activeDocTarget.type === "companion" && this.companionViewMode === "pdf");
      if (!inPdf) return;
      ev.preventDefault();
      if (this.autoFitPdf) {
        this.autoFitPdf = false;
        writeBoolPref("rs_auto_fit_pdf", false);
      }
      const step = ev.deltaY < 0 ? 0.1 : -0.1;
      const next = Math.max(0.45, Math.min(3.0, Number((this.zoomScale + step).toFixed(2))));
      if (next !== this.zoomScale) {
        this._recordLayoutZoom(next);
        this.applyZoomScale(next, { anchorClientY: ev.clientY, delayMs: 140 });
      }
    },

    adjustZoom(delta) {
      if (this.autoFitPdf) {
        this.autoFitPdf = false;
        writeBoolPref("rs_auto_fit_pdf", false);
      }
      const next = Math.max(0.45, Math.min(3.0, Number((this.zoomScale + delta).toFixed(2))));
      this._recordLayoutZoom(next);
      this.applyZoomScale(next, { preserveScroll: true, delayMs: 90 });
    },

    resetZoom() {
      this.autoFitPdf = false;
      writeBoolPref("rs_auto_fit_pdf", false);
      this._recordLayoutZoom(1.0);
      this.applyZoomScale(1.0, { preserveScroll: true, delayMs: 60 });
    },

    // ---------------- Patent Management Workbench Methods ----------------

    async switchWorkbench(wb) {
      if (wb === "paper" && !this.isPaperEnabled()) {
        this.showToast("论文管理工作台当前未启用或未安装");
        return;
      }
      if (wb === "patent" && !this.isPatentEnabled()) {
        this.showToast("专利管理工作台当前未启用或未安装");
        return;
      }
      if (this.activeWorkbench === wb) return;
      this.globalLoadingText = wb === "patent" ? "正在切换至专利管理..." : "正在切换至论文管理...";
      this.globalLoading = true;
      const t0 = performance.now();
      try {
        this.activeWorkbench = wb;
        await apiJson("/api/workbench", { method: "PUT", body: JSON.stringify({ workbench: wb }) });
        if (wb === "patent") {
          this._schedulePdfRelease(10000);
          await this.loadPatentState();
        } else {
          this._cancelPdfRelease();
          if (this._pdfReleased && this.activeManuscript) {
            this.$nextTick(() => this.renderPdf(true));
          }
        }
        this.$nextTick(() => this.updateToolbarScrollState());
      } finally {
        const waitMs = Math.max(0, 260 - (performance.now() - t0));
        setTimeout(() => {
          this.globalLoading = false;
        }, waitMs);
      }
    },

    async jumpToPatentAlert(alert) {
      if (!this.isPatentEnabled()) return;
      this.activeWorkbench = "patent";
      await apiJson("/api/workbench", { method: "PUT", body: JSON.stringify({ workbench: "patent" }) });
      if (alert?.patent_path && !this.isCurrentPatent(alert.patent_path)) {
        await this.openPatentPath(alert.patent_path);
      } else {
        await this.loadPatentState();
      }
      this.patentMainTab = "timeline";
    },

    togglePatentFeedbackCollapse() {
      this.patentFeedbackCollapsed = !this.patentFeedbackCollapsed;
      writeBoolPref("rs_patent_fb_collapsed", this.patentFeedbackCollapsed);
    },

    isCurrentPatent(path) {
      return Boolean(this.patent.patent_dir) && this.patent.patent_dir.toLowerCase() === String(path).toLowerCase();
    },

    patentTypeLabel(t) {
      return { invention: "发明", utility_model: "实用", design: "外观" }[t] || "发明";
    },

    patentStageLabel(st) {
      return (this.patentStages.find((x) => x.key === st) || { label: st || "草稿" }).label;
    },

    patentStageIndex(st) {
      const idx = this.patentStages.findIndex((x) => x.key === st);
      return idx >= 0 ? idx : 0;
    },

    patentStageHint(st) {
      const hints = {
        drafting: "当前处于「交底撰写」阶段：完善技术交底书、附图及附图标记（101-模块名），完成后导出 Word 发给专利代理。",
        agency_review: "当前处于「代理修改」阶段：在左侧看板接收代理模糊意见、对比代理修改稿 Word 修订与批注，并生成确认单。",
        filed: "当前处于「递交受理」阶段：登记官方申请号与申请日，系统将据此锁定后续每年专利年费周年节点。",
        prelim_exam: "当前处于「初审」阶段：关注形式补正与受理通知书，如有官方补正截止日可在下方添加自定义节点提醒。",
        substantive_exam: "当前处于「实审 / OA」阶段：在左侧看板拆解审查员 OA 意见，留存快照记录每次答复调整。",
        granted: "当前处于「授权维持」阶段：填写授权公告日与费减比例后，系统自动计算第 1~N 年度 CNIPA 年费与滞纳截止预警。",
      };
      return hints[st] || "";
    },

    async setPatentStage(stageKey) {
      if (!this.patent.patent_dir) return;
      this.patentMetaForm.stage = stageKey;
      try {
        const st = await apiJson("/api/patents/meta", {
          method: "PUT",
          body: JSON.stringify({ stage: stageKey }),
        });
        this.applyPatentState(st);
        this.showToast(`已切换至「${this.patentStageLabel(stageKey)}」并自动保存`);
      } catch (err) {
        this.showToast(`切换阶段失败: ${err.message}`);
      }
    },

    async loadPatentState() {
      const st = await apiJson("/api/patents/state");
      this.applyPatentState(st);
      if (st.patent_dir && st.documents?.length) {
        const exists = st.documents.some((d) => d.rel_path === this.patentDocRel);
        if (!exists) this.patentDocRel = st.documents[0].rel_path;
        await this.loadPatentDocument();
      }
    },

    applyPatentState(st) {
      this.patent = st;
      this.patentAlerts = st.alerts || [];
      if (Array.isArray(st.headings) && st.headings.length > 0 && !st.headings.includes(this.insertTargetSection)) {
        this.insertTargetSection = st.headings[0];
      }
      this.patentMetaForm = JSON.parse(
        JSON.stringify({
          title: "",
          patent_type: "invention",
          application_no: "",
          inventors: "",
          agency: "",
          stage: "drafting",
          filing_date: "",
          grant_date: "",
          fee_reduction: 0,
          figures: [],
          reference_numerals: [],
          tables: [],
          fee_payments: [],
          custom_deadlines: [],
          ...(st.meta || {}),
        }),
      );
      if (st.reminders) {
        this.reminderForm = {
          advance_days: st.reminders.advance_days ?? 30,
          task_registered: Boolean(st.reminders.task_registered),
          daily_time: st.reminders.daily_time || "09:30",
          smtp: {
            enabled: false,
            host: "",
            port: 465,
            ssl: true,
            username: "",
            password: "",
            to_email: "",
            ...(st.reminders.smtp || {}),
          },
        };
      }
    },

    openPatentModal() {
      this.patentOpenForm = { path: "", name: "", patent_type: "invention" };
      this.showPatentModal = true;
    },

    async pickPatentFolder() {
      try {
        const res = await apiJson("/api/settings/select-dir", { method: "POST" });
        if (res.path) {
          this.patentOpenForm.path = res.path;
          if (!this.patentOpenForm.name) {
            this.patentOpenForm.name = res.path.replace(/[/\\]+$/, "").split(/[/\\]/).pop() || "";
          }
        }
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async confirmOpenPatent() {
      if (!this.patentOpenForm.path.trim()) return;
      try {
        const st = await apiJson("/api/patents/open", {
          method: "POST",
          body: JSON.stringify(this.patentOpenForm),
        });
        this.showPatentModal = false;
        this.applyPatentState(st);
        if (st.documents?.length) {
          this.patentDocRel = st.documents[0].rel_path;
          await this.loadPatentDocument();
        }
        this.showToast("已打开专利工程");
      } catch (err) {
        this.showToast(`打开失败: ${err.message}`);
      }
    },

    async openPatentPath(path) {
      const st = await apiJson("/api/patents/open", { method: "POST", body: JSON.stringify({ path }) });
      this.applyPatentState(st);
      if (st.documents?.length) {
        this.patentDocRel = st.documents[0].rel_path;
        await this.loadPatentDocument();
      }
    },

    async openDemoPatent() {
      const st = await apiJson("/api/patents/demo", { method: "POST" });
      this.applyPatentState(st);
      this.patentDocRel = "submissions/代理修改稿_v2.docx";
      this.patentMainTab = "doc";
      await this.loadPatentDocument();
      this.showToast("已加载示例专利工程（含 Word 批注修订与年费倒计时）");
    },

    async togglePinPatent(item) {
      const res = await apiJson("/api/patents/history", {
        method: "PATCH",
        body: JSON.stringify({ path: item.path, pinned: !item.pinned }),
      });
      this.patent.patent_history = res.patent_history || [];
    },

    requestRemovePatent(item) {
      this.askConfirm({
        title: "移除专利记录",
        message: `确认将「${item.name}」从专利项目库移除？仅移除记录，不会删除磁盘文件。`,
        confirmText: "确认移除",
        onConfirm: async () => {
          const res = await apiJson("/api/patents/history", {
            method: "DELETE",
            body: JSON.stringify({ path: item.path }),
          });
          this.patent.patent_history = res.patent_history || [];
          this.patentAlerts = res.alerts || [];
          if (this.isCurrentPatent(item.path)) {
            this.patent.patent_dir = "";
          }
          this.showToast("已移除专利记录");
        },
      });
    },

    async selectPatentDocument(rel) {
      this.patentMainTab = "doc";
      this.patentDocRel = rel;
      this.patentDocRev = "";
      this.patentEditingMd = false;
      await this.loadPatentDocument();
    },

    async loadPatentDocument() {
      if (!this.patent.patent_dir || !this.patentDocRel) return;
      this.isLoadingPatentDoc = true;
      try {
        const q = new URLSearchParams({ rel: this.patentDocRel, rev: this.patentDocRev || "" });
        this.patentDoc = await apiJson(`/api/patents/document?${q.toString()}`);
      } catch (err) {
        this.showToast(err.message);
      } finally {
        this.isLoadingPatentDoc = false;
      }
    },

    togglePatentMdEdit() {
      if (!this.patentEditingMd) {
        this.patentMdDraft = this.patentDoc.raw_markdown || "";
      }
      this.patentEditingMd = !this.patentEditingMd;
    },

    async savePatentMarkdown() {
      const res = await apiJson("/api/patents/markdown", {
        method: "PUT",
        body: JSON.stringify({ rel: this.patentDocRel, content: this.patentMdDraft }),
      });
      this.patentDoc = res.document;
      this.patent.numeral_check = res.numeral_check;
      this.patentEditingMd = false;
      this.showToast("Markdown 交底书已保存并重新核查附图标记");
    },

    async exportPatentDocx() {
      if (!this.patent.patent_dir || this.isExportingDocx) return;
      this.isExportingDocx = true;
      try {
        const res = await apiJson("/api/patents/export-docx", {
          method: "POST",
          body: JSON.stringify({
            source_md: "disclosure.md",
            snapshot: true,
            pick_save_path: this.isDesktopShell,
          }),
        });
        if (res.cancelled) return;
        if (res.state) this.applyPatentState(res.state);
        if (res.exported_rel) {
          this.patentDocRel = res.exported_rel;
          this.patentDocRev = "";
          this.patentMainTab = "doc";
          await this.loadPatentDocument();
        }
        const savedPath = res.exported_path || res.exported_rel;
        this.showToast(`已导出 Word 交底书: ${savedPath}`, res.exported_path ? "打开所在目录" : "", res.exported_path || "");
      } catch (err) {
        this.showToast(`导出失败: ${err.message}`);
      } finally {
        this.isExportingDocx = false;
      }
    },

    async openPatentDiffTab() {
      this.patentMainTab = "diff";
      if (!this.patentDiffForm.left_rev && (this.patent.snapshots || []).length > 1) {
        this.patentDiffForm.left_rev = this.patent.snapshots[this.patent.snapshots.length - 1].ref;
      }
      await this.runPatentDiff();
    },

    async runPatentDiff() {
      if (!this.patent.patent_dir) return;
      this.isRunningPatentDiff = true;
      const q = new URLSearchParams(this.patentDiffForm);
      try {
        this.patentDiffResult = await apiJson(`/api/patents/diff?${q.toString()}`);
      } catch (err) {
        this.showToast(`对比失败: ${err.message}`);
      } finally {
        this.isRunningPatentDiff = false;
      }
    },

    formatSnapshotOption(s) {
      if (!s) return "";
      const tagStr = Array.isArray(s.tags) && s.tags.length > 0 ? `[${s.tags.join(", ")}] ` : "";
      const msg = String(s.subject || "").replace(/^export:\s*/i, "").slice(0, 26);
      return `${tagStr}${s.date || ""} · ${msg}`;
    },

    async swapPatentDiffSides() {
      const f = this.patentDiffForm;
      this.patentDiffForm = {
        left_rel: f.right_rel,
        left_rev: f.right_rev,
        right_rel: f.left_rel,
        right_rev: f.left_rev,
      };
      await this.runPatentDiff();
    },

    async setDiffLeftSnapshot(s) {
      this.patentDiffForm.left_rev = s ? s.ref : "";
      await this.runPatentDiff();
    },

    async setDiffRightSnapshot(s) {
      this.patentDiffForm.right_rev = s ? s.ref : "";
      await this.runPatentDiff();
    },

    openSnapshotModal() {
      this.snapshotForm = { message: "", tag: "" };
      this.showSnapshotModal = true;
    },

    async confirmCreateSnapshot() {
      try {
        const res = await apiJson("/api/patents/snapshots", {
          method: "POST",
          body: JSON.stringify(this.snapshotForm),
        });
        this.applyPatentState(res.state);
        this.showSnapshotModal = false;
        this.showToast(`已保存版本快照 ${res.snapshot.ref}`);
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async openPatentSettings() {
      try {
        await this.loadPatentState();
      } catch {
        // Ignore if no patent is active yet; reminder/SMTP settings are still editable.
      }
      this.showPatentSettingsModal = true;
    },

    async importPatentFigure() {
      try {
        const res = await apiJson("/api/patents/figures/import", {
          method: "POST",
          body: JSON.stringify({ pick_dialog: true }),
        });
        if (!res.cancelled && res.state) {
          this.figureCacheBust += 1;
          this.applyPatentState(res.state);
          this.showToast(`已导入附图: ${res.filename}`);
        }
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async updateFigureCaption(filename, caption) {
      const figs = (this.patentMetaForm.figures || []).map((f) =>
        f.filename === filename ? { ...f, caption } : f,
      );
      if (!figs.some((f) => f.filename === filename)) {
        figs.push({ filename, caption });
      }
      this.patentMetaForm.figures = figs;
      await this.savePatentMeta();
    },

    copyFigureMdSnippet(fig) {
      this.copyAiPrompt(`![${fig.caption}](figures/${fig.filename})`, `fig_${fig.filename}`);
    },

    async insertSnippetToDisclosure(snippet, toastMsg = "已插入交底书正文") {
      try {
        const res = await apiJson("/api/patents/insert-snippet", {
          method: "POST",
          body: JSON.stringify({ snippet, section_heading: this.insertTargetSection || "" }),
        });
        if (res.state) this.applyPatentState(res.state);
        if (this.patentDocRel === "disclosure.md" && res.document) {
          this.patentDoc = res.document;
        }
        this.showToast(toastMsg);
      } catch (err) {
        this.showToast(`插入失败: ${err.message}`);
      }
    },

    async insertFigureToDoc(fig) {
      const snip = `![${fig.caption}](figures/${fig.filename})`;
      await this.insertSnippetToDisclosure(snip, `已将「图${fig.fig_no}」插入交底书`);
    },

    async movePatentFigure(idx, delta) {
      const figs = (this.patent.figures || []).map((f) => ({ filename: f.filename, caption: f.caption }));
      const next = idx + delta;
      if (next < 0 || next >= figs.length) return;
      [figs[idx], figs[next]] = [figs[next], figs[idx]];
      this.patentMetaForm.figures = figs;
      await this.savePatentMeta();
    },

    deletePatentFigure(fig, ev) {
      this.askInlineConfirm(ev, async () => {
        const res = await apiJson(`/api/patents/figures/${encodeURIComponent(fig.filename)}`, { method: "DELETE" });
        if (res.state) this.applyPatentState(res.state);
        this.figureCacheBust += 1;
        this.showToast(`已删除附图 ${fig.filename}`);
      });
    },

    async adoptUndeclaredNumeral(code) {
      if (!Array.isArray(this.patentMetaForm.reference_numerals)) this.patentMetaForm.reference_numerals = [];
      if (!this.patentMetaForm.reference_numerals.some((x) => x.code === code)) {
        this.patentMetaForm.reference_numerals.push({ code, name: `部件${code}` });
        await this.savePatentMeta();
      }
    },

    async insertNumeralToDoc(item) {
      if (!item?.code || !item?.name) return;
      await this.insertSnippetToDisclosure(`${item.name}（${item.code}）`, `已插入「${item.name}（${item.code}）」`);
    },

    addPatentTable(kind = "blank") {
      if (!Array.isArray(this.patentMetaForm.tables)) this.patentMetaForm.tables = [];
      const presets = {
        prior_art: {
          title: "表1 本发明与现有技术方案对比表",
          headers: ["对比维度", "现有技术", "本发明方案", "技术效果"],
          rows: [
            ["核心机制", "静态规则/人工处理", "自适应动态优化", "准确率与效率提升"],
            ["资源开销", "较高", "可控低开销", "降低部署成本"],
          ],
        },
        ablation: {
          title: "表2 关键模块性能对比实验数据表",
          headers: ["实验组别", "准确率 (%)", "平均耗时 (ms)", "结论说明"],
          rows: [
            ["基线方法", "82.4", "145", "基准性能"],
            ["本发明完整方案", "94.1", "48", "显著优于基线"],
          ],
        },
        module: {
          title: "表3 核心系统模块与附图标记对应表",
          headers: ["附图标记", "模块名称", "核心功能说明"],
          rows: [
            ["101", "数据采集模块", "获取并预处理原始输入数据"],
            ["102", "核心处理模块", "执行特征提取与计算决策"],
          ],
        },
        blank: {
          title: `表${this.patentMetaForm.tables.length + 1} 技术参数对比表`,
          headers: ["项目", "说明", "备注"],
          rows: [
            ["参数1", "", ""],
            ["参数2", "", ""],
          ],
        },
      };
      const tpl = presets[kind] || presets.blank;
      this.patentMetaForm.tables.push({
        id: "TBL-" + Date.now(),
        title: tpl.title,
        headers: [...tpl.headers],
        rows: tpl.rows.map((r) => [...r]),
      });
    },

    removePatentTable(idx, ev) {
      this.askInlineConfirm(ev, () => {
        this.patentMetaForm.tables.splice(idx, 1);
      });
    },

    addTableRow(tbl) {
      tbl.rows.push(Array(tbl.headers.length).fill(""));
    },

    removeTableRow(tbl, ridx, ev) {
      if (tbl.rows.length <= 1) return;
      this.askInlineConfirm(ev, () => {
        if (tbl.rows.length > 1) tbl.rows.splice(ridx, 1);
      });
    },

    addTableCol(tbl) {
      tbl.headers.push(`列${tbl.headers.length + 1}`);
      tbl.rows.forEach((r) => r.push(""));
    },

    removeTableCol(tbl, cidx, ev) {
      if (tbl.headers.length <= 1) return;
      this.askInlineConfirm(ev, () => {
        if (tbl.headers.length <= 1) return;
        tbl.headers.splice(cidx, 1);
        tbl.rows.forEach((r) => r.splice(cidx, 1));
      });
    },

    tableToMarkdown(tbl) {
      const esc = (v) => String(v ?? "").replace(/\|/g, "\\|").replace(/\r?\n/g, " ");
      const head = "| " + tbl.headers.map(esc).join(" | ") + " |";
      const sep = "| " + tbl.headers.map(() => "---").join(" | ") + " |";
      const body = tbl.rows.map((r) => "| " + tbl.headers.map((_, i) => esc(r[i] ?? "")).join(" | ") + " |").join("\n");
      const titleLine = tbl.title ? `**${tbl.title}**\n\n` : "";
      return `${titleLine}${head}\n${sep}\n${body}`;
    },

    async insertTableToDoc(tbl) {
      await this.savePatentMeta();
      await this.insertSnippetToDisclosure(this.tableToMarkdown(tbl), `已将「${tbl.title || "表格"}」插入交底书（导出 Word 时自动转为规范表格）`);
    },

    copyTableMarkdown(tbl) {
      this.copyAiPrompt(this.tableToMarkdown(tbl), `tbl_${tbl.id}`);
    },

    async openAllPatentRemindersModal() {
      try {
        const res = await apiJson("/api/patents/reminders/projects");
        this.allPatentReminders = res.projects || [];
        this.showAllPatentRemindersModal = true;
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async toggleProjectReminder(proj) {
      try {
        const res = await apiJson("/api/patents/reminders/projects", {
          method: "PUT",
          body: JSON.stringify({ path: proj.path, reminder_enabled: !proj.reminder_enabled }),
        });
        this.allPatentReminders = res.projects || [];
        this.patentAlerts = res.alerts || [];
        if (this.patent) this.patent.patent_history = res.patent_history || [];
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async setAllProjectReminders(flag) {
      try {
        const res = await apiJson("/api/patents/reminders/projects", {
          method: "PUT",
          body: JSON.stringify({ all_enabled: flag }),
        });
        this.allPatentReminders = res.projects || [];
        this.patentAlerts = res.alerts || [];
        if (this.patent) this.patent.patent_history = res.patent_history || [];
        this.showToast(flag ? "已开启全部专利提醒" : "已静音全部专利提醒");
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async jumpToProjectFromReminder(proj) {
      this.showAllPatentRemindersModal = false;
      this.showPatentSettingsModal = false;
      this.activeWorkbench = "patent";
      await apiJson("/api/workbench", { method: "PUT", body: JSON.stringify({ workbench: "patent" }) });
      await this.openPatentPath(proj.path);
      this.patentMainTab = "timeline";
    },

    addReferenceNumeral() {
      if (!Array.isArray(this.patentMetaForm.reference_numerals)) this.patentMetaForm.reference_numerals = [];
      this.patentMetaForm.reference_numerals.push({ code: "", name: "" });
    },

    removeReferenceNumeral(idx, ev) {
      this.askInlineConfirm(ev, () => {
        this.patentMetaForm.reference_numerals.splice(idx, 1);
      });
    },

    async refreshNumeralCheck() {
      this.patent.numeral_check = await apiJson("/api/patents/numerals/check");
      this.showToast("已完成附图标记核查");
    },

    numeralStatusClass(code) {
      const hit = (this.patent.numeral_check?.items || []).find((x) => x.code === code);
      if (!hit) return "";
      return hit.status === "ok" ? "char-ok" : "char-over";
    },

    numeralStatusText(code) {
      const hit = (this.patent.numeral_check?.items || []).find((x) => x.code === code);
      if (!hit) return "保存后核查";
      if (hit.status === "ok") return `正常 (命中 ${hit.code_hits} 次)`;
      if (hit.status === "name_mismatch") return "模块称谓与正文不一致";
      return "正文中未出现";
    },

    addCustomDeadline() {
      if (!Array.isArray(this.patentMetaForm.custom_deadlines)) this.patentMetaForm.custom_deadlines = [];
      this.patentMetaForm.custom_deadlines.push({
        id: "DL-" + Date.now(),
        title: "",
        due_date: "",
        done: false,
      });
    },

    removeCustomDeadline(idx, ev) {
      this.askInlineConfirm(ev, () => {
        this.patentMetaForm.custom_deadlines.splice(idx, 1);
      });
    },

    async markPatentFeePaid(row) {
      const payments = Array.isArray(this.patentMetaForm.fee_payments) ? [...this.patentMetaForm.fee_payments] : [];
      payments.push({
        year: row.year,
        paid_at: new Date().toISOString().slice(0, 10),
        amount: row.estimated_fee,
      });
      this.patentMetaForm.fee_payments = payments;
      await this.savePatentMeta();
      this.showToast(`已登记第 ${row.year} 年度年费`);
    },

    async savePatentMeta() {
      const st = await apiJson("/api/patents/meta", {
        method: "PUT",
        body: JSON.stringify(this.patentMetaForm),
      });
      this.applyPatentState(st);
      this.showToast("已保存专利元数据与时间表");
    },

    async toggleWindowsReminderTask(enabled) {
      try {
        const res = await apiJson("/api/patents/reminders/settings", {
          method: "PUT",
          body: JSON.stringify({ ...this.reminderForm, task_enabled: enabled }),
        });
        this.applyPatentState({ ...this.patent, reminders: res.reminders, alerts: res.alerts });
        this.showToast(res.task?.message || (enabled ? "已开启每日提醒" : "已关闭每日提醒"));
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async saveReminderSettings() {
      const res = await apiJson("/api/patents/reminders/settings", {
        method: "PUT",
        body: JSON.stringify(this.reminderForm),
      });
      this.applyPatentState({ ...this.patent, reminders: res.reminders, alerts: res.alerts });
      this.showToast("提醒策略已保存");
    },

    async testPatentReminder(emailOnly = false) {
      try {
        await apiJson("/api/patents/reminders/test", {
          method: "POST",
          body: JSON.stringify({ email_only: emailOnly, smtp: this.reminderForm.smtp }),
        });
        this.showToast(emailOnly ? "测试邮件已发送" : "已发送桌面系统通知");
      } catch (err) {
        this.showToast(`测试失败: ${err.message}`);
      }
    },

    // Patent Fuzzy Feedback Workbench
    patentResolvedCount() {
      return (this.patent.feedback?.items || []).filter((i) => i.status === "resolved").length;
    },

    patentFeedbackPct() {
      const total = (this.patent.feedback?.items || []).length;
      return total ? Math.round((this.patentResolvedCount() / total) * 100) : 0;
    },

    filteredPatentFeedback() {
      const items = this.patent.feedback?.items || [];
      if (this.patentSourceFilter === "ALL") return items;
      if (this.patentSourceFilter === "need_confirm") return items.filter((i) => i.status === "need_confirm");
      return items.filter((i) => i.source === this.patentSourceFilter);
    },

    patentSourceLabel(src) {
      return { agent: "代理师", examiner: "审查员 OA", internal: "内部自查" }[src] || src;
    },

    patentStatusText(st) {
      return { pending: "待修改", need_confirm: "待确认", revised: "已改稿", resolved: "已闭环" }[st] || st;
    },

    patentCardClass(st) {
      return { pending: "pending", need_confirm: "pending", revised: "agent_done", resolved: "verified" }[st] || "pending";
    },

    async cyclePatentFeedbackStatus(item) {
      const order = ["pending", "need_confirm", "revised", "resolved"];
      const next = order[(order.indexOf(item.status) + 1) % order.length];
      const res = await apiJson(`/api/patents/feedback/items/${encodeURIComponent(item.id)}`, {
        method: "PATCH",
        body: JSON.stringify({ status: next }),
      });
      this.patent.feedback = res.feedback;
    },

    openRawFeedbackModal() {
      this.rawFeedbackForm = { source_label: "微信-专利代理师", raw_text: "" };
      this.showRawFeedbackModal = true;
    },

    async saveRawFeedback() {
      try {
        const res = await apiJson("/api/patents/feedback/raw", {
          method: "POST",
          body: JSON.stringify(this.rawFeedbackForm),
        });
        this.patent.feedback = res.feedback;
        this.showRawFeedbackModal = false;
        this.showRawInbox = true;
        this.showToast("已收入模糊意见原件");
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async importDocxComments() {
      const res = await apiJson("/api/patents/feedback/import-docx", {
        method: "POST",
        body: JSON.stringify({ rel: this.patentDocRel }),
      });
      this.patent.feedback = res.feedback;
      this.showToast(`已从 Word 批注导入 ${res.added} 条意见（共 ${res.total_comments} 条批注）`);
    },

    openFeedbackItemModal(item = null) {
      if (item) {
        this.feedbackItemForm = { isEdit: true, ...item };
      } else {
        this.feedbackItemForm = {
          isEdit: false,
          id: "",
          source: "agent",
          category: "clarify_needed",
          original_fuzzy_note: "",
          action_plan: "",
          clarification_question: "",
          target_section: "",
          reply_draft: "",
          status: "pending",
        };
      }
      this.showFeedbackItemModal = true;
    },

    async saveFeedbackItem() {
      try {
        let res;
        if (this.feedbackItemForm.isEdit) {
          res = await apiJson(`/api/patents/feedback/items/${encodeURIComponent(this.feedbackItemForm.id)}`, {
            method: "PATCH",
            body: JSON.stringify(this.feedbackItemForm),
          });
        } else {
          res = await apiJson("/api/patents/feedback/items", {
            method: "POST",
            body: JSON.stringify(this.feedbackItemForm),
          });
        }
        this.patent.feedback = res.feedback;
        this.showFeedbackItemModal = false;
      } catch (err) {
        this.showToast(err.message);
      }
    },

    requestDeleteFeedbackItem(item, ev) {
      this.askInlineConfirm(ev, async () => {
        const res = await apiJson(`/api/patents/feedback/items/${encodeURIComponent(item.id)}`, {
          method: "DELETE",
        });
        this.patent.feedback = res.feedback;
        this.showToast(`已删除 ${item.id}`);
      });
    },

    async exportPatentReplySheet() {
      const res = await apiJson("/api/patents/feedback/export?format=md");
      this.patentReplyExportContent = res.content || "";
      this.showReplyExportModal = true;
    },

    async exportPatentReplyWord() {
      try {
        const res = await apiJson("/api/patents/feedback/export", {
          method: "POST",
          body: JSON.stringify({ format: "docx", pick_save_path: this.isDesktopShell }),
        });
        if (res.cancelled) return;
        await this.loadPatentState();
        const savedPath = res.exported_path || res.exported_rel;
        this.showToast(`已导出 Word 确认单: ${savedPath}`, res.exported_path ? "打开所在目录" : "", res.exported_path || "");
      } catch (err) {
        this.showToast(`导出失败: ${err.message}`);
      }
    },

    async savePatentReplyMarkdown() {
      if (!this.isDesktopShell) {
        const blob = new Blob([this.patentReplyExportContent], { type: "text/markdown;charset=utf-8" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "代理沟通确认单.md";
        a.click();
        URL.revokeObjectURL(a.href);
        return;
      }
      try {
        const res = await apiJson("/api/patents/feedback/export", {
          method: "POST",
          body: JSON.stringify({ format: "md", pick_save_path: true }),
        });
        if (!res.cancelled && res.exported_path) {
          this.showToast(`已导出确认单: ${res.exported_path}`, "打开所在目录", res.exported_path);
        }
      } catch (err) {
        this.showToast(`导出失败: ${err.message}`);
      }
    },

    openAiPatentPopover(toggle = false) {
      this.cancelCloseAiPatentPopover();
      this.showAiPatentPopover = toggle ? !this.showAiPatentPopover : true;
    },

    scheduleCloseAiPatentPopover() {
      this.cancelCloseAiPatentPopover();
      this._patentPopoverTimer = setTimeout(() => {
        this.showAiPatentPopover = false;
      }, 220);
    },

    cancelCloseAiPatentPopover() {
      if (this._patentPopoverTimer) {
        clearTimeout(this._patentPopoverTimer);
        this._patentPopoverTimer = null;
      }
    },

    patentInitPrompt() {
      const pdir = this.patent.patent_dir || "<专利目录>";
      return `请协助我在目录（${pdir}）下规范撰写/完善专利技术交底书：

1. 正文写入：${pdir}\\disclosure.md
   - 包含：一、发明创造名称；二、技术领域；三、背景技术与缺陷；四、发明内容（技术问题、技术方案、有益效果）；五、附图说明；六、具体实施方式。
   - 所有核心组件与算法模块在首次出现及后续步骤中请使用统一命名与附图标记，例如「子图裁剪模块（102）」。
   - 插图请保存在 ${pdir}\\figures\\ 下，并在正文中用 ![图1 说明](figures/fig1.png) 引用。
2. 附图标记同步：
   - 请同时将全部「标号-名称」字典写入 ${pdir}\\.patent_meta.json 的 "reference_numerals" 数组，方便 Rebuttal Sidecar 自动核查一致性。`;
    },

    patentFeedbackPrompt() {
      const pdir = this.patent.patent_dir || "<专利目录>";
      const title = this.patent.meta?.title || "当前专利";
      return `下面是我收到的专利代理师 / 审查员原始反馈（可能较为口语、模糊）。请读取 ${pdir}\\disclosure.md 与 ${pdir}\\.patent_feedback.json，帮我将每条模糊意见拆解为可执行修改点：

1. 目标文件：${pdir}\\.patent_feedback.json
2. 输出格式规范（追加到 items 数组）：
   {
     "patent": "${title}",
     "items": [
       {
         "id": "AG-1",
         "source": "agent",
         "category": "claim_scope",
         "original_fuzzy_note": "保留代理师/审查员的模糊原话",
         "action_plan": "拆解为对 disclosure.md 的具体补充或修改措施",
         "clarification_question": "若原话存在歧义或需与代理确认保护范围，写出反问问题；清晰则留空",
         "target_section": "对应的章节或附图模块",
         "reply_draft": "可发给代理/写进意见陈述书的答复草稿",
         "status": "need_confirm"
       }
     ]
   }
3. 如你同时修改了 disclosure.md，请将该条 status 标为 "revised"，保存文件后软件会自动同步刷新看板。`;
    },

    // ---------------- MCP Server Controls ----------------

    async loadMcpInfo() {
      try {
        const info = await apiJson("/api/mcp/info");
        this.mcpInfo = info;
        this.mcpForm = {
          enabled: Boolean(info.enabled),
          fixed_port: Number(info.fixed_port || 0),
          require_auth: Boolean(info.require_auth),
        };
      } catch {
        // Ignore on initial boot if unavailable.
      }
    },

    async openMcpModal() {
      await Promise.allSettled([this.loadMcpInfo(), this.loadSkillsInfo()]);
      this.showMcpModal = true;
    },

    async loadSkillsInfo() {
      try {
        this.skillsInfo = await apiJson("/api/skills");
      } catch {
        // Ignore if unavailable.
      }
    },

    async installSkillsToTarget(targetId) {
      this.installingSkillTarget = targetId;
      try {
        const res = await apiJson("/api/skills/install", {
          method: "POST",
          body: JSON.stringify({ target_id: targetId }),
        });
        this.skillsInfo = { skills: res.skills || [], targets: res.targets || [] };
        this.showToast(`已同步 ${res.count || 0} 套 Skill 至 ${res.target_label || res.dest_dir}`, "打开目录", res.dest_dir || "");
      } catch (err) {
        this.showToast(`Skill 同步失败: ${err.message}`);
      } finally {
        this.installingSkillTarget = "";
      }
    },

    mcpConfigSnippet() {
      const snips = this.mcpInfo?.snippets || {};
      return snips[this.mcpSnippetTab] || snips.json_http || "";
    },

    async saveMcpSettings() {
      try {
        const prevPort = Number(this.mcpInfo.fixed_port || 0);
        const info = await apiJson("/api/mcp/settings", {
          method: "PUT",
          body: JSON.stringify(this.mcpForm),
        });
        this.mcpInfo = info;
        this.mcpForm = {
          enabled: Boolean(info.enabled),
          fixed_port: Number(info.fixed_port || 0),
          require_auth: Boolean(info.require_auth),
        };
        if (Number(info.fixed_port || 0) !== prevPort) {
          this.showToast("MCP 设置已保存（首选端口将在下次启动软件时生效）");
        } else {
          this.showToast("MCP 设置已保存");
        }
      } catch (err) {
        this.showToast(err.message);
      }
    },

    async regenerateMcpToken() {
      try {
        const info = await apiJson("/api/mcp/settings", {
          method: "PUT",
          body: JSON.stringify({ ...this.mcpForm, regenerate_token: true }),
        });
        this.mcpInfo = info;
        this.showToast("已生成新的 MCP Bearer Token");
      } catch (err) {
        this.showToast(err.message);
      }
    },

    // ---------------- Built-in ConPTY Terminal ----------------

    async initTerminalMeta() {
      try {
        const info = await apiJson("/api/terminal/info");
        this.terminalToken = info.token || "";
        this.terminalConfig = {
          shell: info.shell || "auto",
          presets: Array.isArray(info.presets) ? info.presets : [],
        };
        this.terminalSessions = Array.isArray(info.sessions) ? info.sessions : [];
      } catch {
        // Ignore on non-supported platforms.
      }
    },

    async _termApi(url, options = {}) {
      return apiJson(url, {
        ...options,
        headers: {
          "X-Sidecar-Term-Token": this.terminalToken,
          ...(options.headers || {}),
        },
      });
    },

    activeProjectDir() {
      if (this.activeWorkbench === "patent" && this.patent?.patent_dir) {
        return this.patent.patent_dir;
      }
      if (this.workspace?.project_root) {
        return this.workspace.project_root;
      }
      return this.patent?.patent_dir || "";
    },

    _scheduleXtermIdleDispose(delayMs = 30000) {
      if (this._termIdleTimer) clearTimeout(this._termIdleTimer);
      this._termIdleTimer = setTimeout(() => {
        this._termIdleTimer = null;
        if (this.terminalOpen && !document.hidden) return;
        for (const [sid, inst] of _termInstances.entries()) {
          inst.es?.close();
          inst.term?.dispose();
          _termInstances.delete(sid);
        }
        if (this.$refs.terminalHost) {
          this.$refs.terminalHost.innerHTML = "";
        }
      }, delayMs);
    },

    _cancelXtermIdleDispose() {
      if (this._termIdleTimer) {
        clearTimeout(this._termIdleTimer);
        this._termIdleTimer = null;
      }
    },

    async toggleTerminal(force) {
      const next = typeof force === "boolean" ? force : !this.terminalOpen;
      this.terminalOpen = next;
      if (!next) {
        this._scheduleXtermIdleDispose(30000);
        return;
      }
      this._cancelXtermIdleDispose();
      try {
        await ensureXtermLoaded();
      } catch (err) {
        this.showToast(`终端组件加载失败: ${err.message}`);
        return;
      }
      if (!this.terminalToken) {
        await this.initTerminalMeta();
      }
      this._ensureTermResizeObserver();
      await this.$nextTick();
      if (this.terminalSessions.length === 0) {
        await this.createTerminalSession();
      } else if (this.activeTerminalId) {
        this._attachActiveXtermDom();
        this.fitActiveTerminal(true);
      }
    },

    _ensureTermResizeObserver() {
      if (this._termResizeObserver || typeof ResizeObserver === "undefined") return;
      const host = this.$refs.terminalHost;
      if (!host) return;
      let rafId = 0;
      this._termResizeObserver = new ResizeObserver(() => {
        if (!this.terminalOpen || rafId) return;
        rafId = requestAnimationFrame(() => {
          rafId = 0;
          this.fitActiveTerminal();
        });
      });
      this._termResizeObserver.observe(host);
    },

    startTerminalResize(ev) {
      const startY = ev.clientY;
      const startH = this.terminalHeight;
      const maxH = Math.max(240, Math.floor(window.innerHeight * 0.68));
      const onMove = (m) => {
        const delta = startY - m.clientY;
        this.terminalHeight = Math.max(150, Math.min(maxH, startH + delta));
        this.fitActiveTerminal();
      };
      const onUp = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
        this.fitActiveTerminal();
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
    },

    async createTerminalSession(options = {}) {
      this._cancelXtermIdleDispose();
      await ensureXtermLoaded();
      if (!this.terminalToken) {
        await this.initTerminalMeta();
      }
      try {
        const body = {
          cwd: options.cwd || this.activeProjectDir() || "",
          shell: options.shell || this.terminalConfig.shell || "auto",
          command: options.command || "",
          title: options.title || "",
          cols: 100,
          rows: 26,
        };
        const res = await this._termApi("/api/terminal/sessions", {
          method: "POST",
          body: JSON.stringify(body),
        });
        const sess = res.session;
        this.terminalSessions = [...this.terminalSessions, sess];
        this.activeTerminalId = sess.id;
        this.terminalOpen = true;
        await this.$nextTick();
        this._mountXtermSession(sess.id);
      } catch (err) {
        this.showToast(`终端启动失败: ${err.message}`);
      }
    },

    async launchTerminalPreset(preset) {
      await this.createTerminalSession({
        cwd: this.activeProjectDir() || "",
        command: preset.command,
        title: preset.label,
      });
    },

    switchTerminalTab(sid) {
      if (this.activeTerminalId === sid) return;
      this.activeTerminalId = sid;
      this.$nextTick(() => {
        this._attachActiveXtermDom();
        this.fitActiveTerminal(true);
      });
    },

    _mountXtermSession(sid) {
      if (_termInstances.has(sid)) {
        this._attachActiveXtermDom();
        this.fitActiveTerminal(true);
        return;
      }
      const TermCtor = window.Terminal;
      const FitCtor = window.FitAddon?.FitAddon;
      if (!TermCtor || !FitCtor) {
        this.showToast("xterm.js 前端库未加载");
        return;
      }

      const term = new TermCtor({
        cursorBlink: true,
        fontSize: 13,
        fontFamily: 'Consolas, "Cascadia Mono", "Microsoft YaHei Mono", monospace',
        scrollback: 5000,
        theme: {
          background: "#141625",
          foreground: "#e2e8f0",
          cursor: "#63dcc9",
          selectionBackground: "rgba(99, 220, 201, 0.28)",
          black: "#1e2238",
          red: "#f87171",
          green: "#34d399",
          yellow: "#fbbf24",
          blue: "#60a5fa",
          magenta: "#c084fc",
          cyan: "#2dd4bf",
          white: "#e2e8f0",
        },
      });
      const fitAddon = new FitCtor();
      term.loadAddon(fitAddon);

      const container = document.createElement("div");
      container.style.width = "100%";
      container.style.height = "100%";
      term.open(container);

      const inst = {
        term,
        fitAddon,
        container,
        es: null,
        inputChain: Promise.resolve(),
      };
      _termInstances.set(sid, inst);

      term.attachCustomKeyEventHandler((ev) => {
        if (ev.type === "keydown" && ev.ctrlKey && ev.shiftKey && ev.code === "KeyC" && term.hasSelection()) {
          navigator.clipboard?.writeText(term.getSelection()).catch(() => {});
          return false;
        }
        if (ev.type === "keydown" && ev.ctrlKey && ev.shiftKey && ev.code === "KeyV") {
          navigator.clipboard?.readText().then((txt) => {
            if (txt) this._sendTerminalInput(sid, txt);
          }).catch(() => {});
          return false;
        }
        return true;
      });

      term.onData((data) => {
        this._sendTerminalInput(sid, data);
      });

      term.onResize(({ cols, rows }) => {
        this._termApi(`/api/terminal/sessions/${encodeURIComponent(sid)}/resize`, {
          method: "POST",
          body: JSON.stringify({ cols, rows }),
        }).catch(() => {});
      });

      this._connectTerminalStream(sid, inst);
      this._attachActiveXtermDom();
      requestAnimationFrame(() => {
        this.fitActiveTerminal(true);
      });
    },

    _attachActiveXtermDom() {
      const host = this.$refs.terminalHost;
      if (!host) return;
      const inst = _termInstances.get(this.activeTerminalId);
      host.innerHTML = "";
      if (inst) {
        host.appendChild(inst.container);
      } else if (this.activeTerminalId) {
        this._mountXtermSession(this.activeTerminalId);
      }
    },

    _connectTerminalStream(sid, inst) {
      if (inst.es) {
        inst.es.close();
      }
      const streamUrl = `/api/terminal/sessions/${encodeURIComponent(sid)}/stream?token=${encodeURIComponent(this.terminalToken)}`;
      const es = new EventSource(streamUrl);
      inst.es = es;
      es.addEventListener("data", (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.d) inst.term.write(msg.d);
        } catch {
          // Ignore malformed frame.
        }
      });
      es.addEventListener("exit", (ev) => {
        let code = 0;
        try {
          code = JSON.parse(ev.data).code ?? 0;
        } catch {
          code = 0;
        }
        inst.term.write(`\r\n\x1b[90m[进程已退出，退出码 ${code}]\x1b[0m\r\n`);
        this.terminalSessions = this.terminalSessions.map((s) =>
          s.id === sid ? { ...s, alive: false, exit_code: code } : s
        );
        es.close();
      });
    },

    _sendTerminalInput(sid, data) {
      const inst = _termInstances.get(sid);
      const send = () =>
        this._termApi(`/api/terminal/sessions/${encodeURIComponent(sid)}/input`, {
          method: "POST",
          body: JSON.stringify({ data }),
        }).catch(() => {});
      if (inst) {
        inst.inputChain = inst.inputChain.then(send);
      } else {
        send();
      }
    },

    fitActiveTerminal(focus = false) {
      if (!this.terminalOpen || !this.activeTerminalId) return;
      const inst = _termInstances.get(this.activeTerminalId);
      if (!inst) return;
      try {
        inst.fitAddon.fit();
        if (focus) inst.term.focus();
      } catch {
        // Ignore fit when hidden/zero-size.
      }
    },

    clearActiveTerminal() {
      const inst = _termInstances.get(this.activeTerminalId);
      inst?.term?.clear();
      inst?.term?.focus();
    },

    cdTerminalToActiveProject() {
      const dir = this.activeProjectDir();
      if (!dir) {
        this.showToast("当前没有打开论文或专利目录");
        return;
      }
      if (!this.activeTerminalId) {
        this.createTerminalSession({ cwd: dir });
        return;
      }
      const escaped = dir.replace(/"/g, '\\"');
      this._sendTerminalInput(this.activeTerminalId, `cd "${escaped}"\r`);
      this.fitActiveTerminal(true);
    },

    requestCloseTerminalSession(sid, ev) {
      this.askInlineConfirm(ev, () => this.closeTerminalSession(sid));
    },

    async closeTerminalSession(sid) {
      const inst = _termInstances.get(sid);
      if (inst) {
        inst.es?.close();
        inst.term?.dispose();
        _termInstances.delete(sid);
      }
      this.terminalSessions = this.terminalSessions.filter((s) => s.id !== sid);
      await this._termApi(`/api/terminal/sessions/${encodeURIComponent(sid)}`, { method: "DELETE" }).catch(() => {});
      if (this.activeTerminalId === sid) {
        this.activeTerminalId = this.terminalSessions[0]?.id || "";
        await this.$nextTick();
        this._attachActiveXtermDom();
        this.fitActiveTerminal(true);
      }
      if (this.terminalSessions.length === 0) {
        this.terminalOpen = false;
      }
    },

    openTerminalPresetModal() {
      this.terminalPresetForm = {
        shell: this.terminalConfig.shell || "auto",
        presets: (this.terminalConfig.presets || []).map((p) => ({ ...p })),
      };
      this.showTerminalPresetModal = true;
    },

    addTerminalPresetRow() {
      this.terminalPresetForm.presets.push({
        id: `custom_${Date.now()}`,
        label: "",
        command: "",
      });
    },

    removeTerminalPresetRow(idx, ev) {
      this.askInlineConfirm(ev, () => {
        this.terminalPresetForm.presets.splice(idx, 1);
      });
    },

    async saveTerminalSettings() {
      try {
        const res = await this._termApi("/api/terminal/settings", {
          method: "PUT",
          body: JSON.stringify(this.terminalPresetForm),
        });
        this.terminalConfig = {
          shell: res.shell || "auto",
          presets: res.presets || [],
        };
        this.showTerminalPresetModal = false;
        this.showToast("终端与预设配置已保存");
      } catch (err) {
        this.showToast(err.message);
      }
    },
  };
}

Alpine.data("sidecarApp", sidecarApp);
window.Alpine = Alpine;
Alpine.start();
