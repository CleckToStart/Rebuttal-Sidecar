/**
 * Offline Typora-style academic Markdown + LaTeX math renderer for Bilingual EN/ZH view.
 * Produces sanitized HTML with KaTeX formula typesetting and clean academic prose hierarchy.
 */

const DEFAULT_MACROS = {
  "\\bm": "\\boldsymbol{#1}",
  "\\R": "\\mathbb{R}",
  "\\E": "\\mathbb{E}",
  "\\N": "\\mathbb{N}",
  "\\Z": "\\mathbb{Z}",
  "\\argmax": "\\operatorname*{arg\\,max}",
  "\\argmin": "\\operatorname*{arg\\,min}",
};

export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function stripMathLabels(expr) {
  return String(expr || "").replace(/\\label\{[^{}]*\}/g, "").trim();
}

function renderKatexExpr(expr, displayMode, katexObj) {
  const cleaned = stripMathLabels(expr);
  if (!cleaned) return "";
  if (katexObj && typeof katexObj.renderToString === "function") {
    try {
      const rendered = katexObj.renderToString(cleaned, {
        displayMode: Boolean(displayMode),
        throwOnError: false,
        strict: false,
        trust: false,
        macros: { ...DEFAULT_MACROS },
      });
      return displayMode ? `<div class="acad-math-block">${rendered}</div>` : rendered;
    } catch {
      // Fallback below if KaTeX fails cleanly
    }
  }
  const safe = escapeHtml(cleaned);
  return displayMode ? `<pre class="acad-math-fallback"><code>${safe}</code></pre>` : `<code class="acad-math-inline-fallback">${safe}</code>`;
}

function extractMathAndCode(rawText, katexObj) {
  const tokens = [];
  const stash = (html, isBlock = false) => {
    const idx = tokens.length;
    tokens.push({ html, isBlock });
    return isBlock ? `\n\n@@ACAD_TOK_${idx}@@\n\n` : `@@ACAD_TOK_${idx}@@`;
  };

  let src = String(rawText ?? "").replace(/\r\n?/g, "\n");

  // 1. Protect fenced code blocks ```...```
  src = src.replace(/```([\w-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
    const cls = lang ? ` class="language-${escapeHtml(lang)}"` : "";
    return stash(`<pre class="acad-code-block"><code${cls}>${escapeHtml(code.replace(/\n$/, ""))}</code></pre>`, true);
  });

  // 2. Protect TeX display math environments (equation, align, gather, multline, cases)
  src = src.replace(
    /\\begin\{(equation|align|gather|multline)\*?\}((?:[\s\S])*?)\\end\{\1\*?\}/g,
    (_, env, body) => {
      let texBody = body.trim();
      if (env === "align") {
        texBody = `\\begin{aligned}\n${texBody}\n\\end{aligned}`;
      } else if (env === "gather" || env === "multline") {
        texBody = `\\begin{gathered}\n${texBody}\n\\end{gathered}`;
      }
      return stash(renderKatexExpr(texBody, true, katexObj), true);
    }
  );

  // 3. Protect \[...\] display math
  src = src.replace(/\\\[([\s\S]*?)\\\]/g, (_, body) => stash(renderKatexExpr(body, true, katexObj), true));

  // 4. Protect $$...$$ display math
  src = src.replace(/\$\$([\s\S]*?)\$\$/g, (_, body) => stash(renderKatexExpr(body, true, katexObj), true));

  // 5. Protect \(...\) inline math
  src = src.replace(/\\\(([\s\S]*?)\\\)/g, (_, body) => stash(renderKatexExpr(body, false, katexObj), false));

  // 6. Protect $...$ inline math carefully (skip \$ escapes and unmatched currency $)
  let out = "";
  let i = 0;
  while (i < src.length) {
    const ch = src[i];
    if (ch === "\\" && i + 1 < src.length && src[i + 1] === "$") {
      out += "\\$";
      i += 2;
      continue;
    }
    if (ch === "$") {
      // Find matching unescaped single $ on same/adjacent line without hitting @@ACAD_TOK_
      let j = i + 1;
      let found = -1;
      while (j < src.length) {
        if (src[j] === "\\" && j + 1 < src.length) {
          j += 2;
          continue;
        }
        if (src[j] === "\n") break;
        if (src[j] === "$") {
          found = j;
          break;
        }
        j += 1;
      }
      if (found > i + 1) {
        const inner = src.slice(i + 1, found);
        const afterClose = src[found + 1] || "";
        const hasEdgeSpace = /^\s/.test(inner) || /\s$/.test(inner);
        const isAdjacentCurrency = /^\d[\d,.\s]*$/.test(inner) && /^\d/.test(afterClose);
        const invalidEdges = hasEdgeSpace || isAdjacentCurrency;
        if (!invalidEdges) {
          out += stash(renderKatexExpr(inner, false, katexObj), false);
          i = found + 1;
          continue;
        }
      }
    }
    out += ch;
    i += 1;
  }

  // 7. Protect inline `code`
  out = out.replace(/`([^`\n]+)`/g, (_, code) => stash(`<code class="acad-inline-code">${escapeHtml(code)}</code>`, false));

  return { text: out, tokens };
}

function formatTexProseAndInlineMarkdown(escapedLine) {
  let s = escapedLine;

  // Remove labels & normalize common TeX prose macros
  s = s.replace(/\\label\{[^{}]*\}/g, "");
  s = s.replace(/\\texorpdfstring\{([^{}]*)\}\{[^{}]*\}/g, "$1");
  s = s.replace(/\\textbf\{([^{}]*)\}/g, "<strong>$1</strong>");
  s = s.replace(/\\(?:textit|emph)\{([^{}]*)\}/g, "<em>$1</em>");
  s = s.replace(/\\texttt\{([^{}]*)\}/g, '<code class="acad-inline-code">$1</code>');
  s = s.replace(/\\textsc\{([^{}]*)\}/g, '<span class="acad-sc">$1</span>');
  s = s.replace(/\\(?:text|textrm|textsf|mbox)\{([^{}]*)\}/g, "$1");
  s = s.replace(/\\underline\{([^{}]*)\}/g, "<u>$1</u>");
  s = s.replace(/\\xspace\b/g, "");

  // Format citations & cross-references cleanly
  s = s.replace(/\\(?:cite[a-zA-Z*]*)(?:\[([^\]]*)\])?\{([^{}]*)\}/g, (_, opt, keys) => {
    const cleanKeys = keys.replace(/\s+/g, "");
    const suffix = opt ? `, ${opt}` : "";
    return `<span class="acad-cite">[${cleanKeys}${suffix}]</span>`;
  });
  s = s.replace(/\\(?:eqref|autoref|[cC]?ref)\{([^{}]*)\}/g, (_, lbl) => `<span class="acad-ref">§${lbl}</span>`);
  s = s.replace(/\\url\{([^{}]*)\}/g, '<span class="acad-url">$1</span>');
  s = s.replace(/\\href\{([^{}]*)\}\{([^{}]*)\}/g, "$2");

  // Gracefully display custom zero-arg prose macros like \DiffSelect{} without leaking raw backslash/braces
  s = s.replace(/\\([A-Za-z][A-Za-z0-9]*)\{\}/g, '<span class="acad-macro">$1</span>');

  // Normalize TeX thin/control spacing & escapes outside math
  s = s.replace(/\\[,;:]/g, "&thinsp;");
  s = s.replace(/\\!/g, "");
  s = s.replace(/\\\s+/g, " ");
  s = s.replace(/\\([%&#_$])/g, "$1");
  s = s.replace(/``/g, "“").replace(/''/g, "”");
  s = s.replace(/---/g, "—").replace(/--/g, "–");
  s = s.replace(/(^|[^\s~])~([^\s~])/g, "$1&nbsp;$2");

  // Markdown inline formatting (safe: input was already HTML-escaped)
  s = s.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/__([^_\n]+)__/g, "<strong>$1</strong>");
  s = s.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
  s = s.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");

  return s;
}

function preprocessTexLists(text) {
  let s = text;
  s = s.replace(/\\begin\{(?:itemize|enumerate)\}/g, "\n");
  s = s.replace(/\\end\{(?:itemize|enumerate)\}/g, "\n");
  s = s.replace(/\\item\b\s*/g, "\n- ");
  return s;
}

function restoreTokens(html, tokens) {
  return html.replace(/@@ACAD_TOK_(\d+)@@/g, (_, idxStr) => {
    const tok = tokens[Number(idxStr)];
    return tok ? tok.html : "";
  });
}

function buildTyporaBlocks(safeText, kind) {
  const lines = safeText.split("\n");
  const blocks = [];
  let i = 0;

  while (i < lines.length) {
    const raw = lines[i];
    const trimmed = raw.trim();
    if (!trimmed) {
      i += 1;
      continue;
    }

    // Standalone display token line
    const soloTokMatch = trimmed.match(/^@@ACAD_TOK_(\d+)@@$/);
    if (soloTokMatch) {
      blocks.push(trimmed);
      i += 1;
      continue;
    }

    // Markdown headings
    const hMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (hMatch) {
      const level = Math.min(4, Math.max(2, hMatch[1].length + 1));
      blocks.push(`<h${level} class="acad-h">${formatTexProseAndInlineMarkdown(hMatch[2])}</h${level}>`);
      i += 1;
      continue;
    }

    // Blockquotes
    if (trimmed.startsWith("&gt;")) {
      const qLines = [];
      while (i < lines.length && lines[i].trim().startsWith("&gt;")) {
        qLines.push(formatTexProseAndInlineMarkdown(lines[i].trim().replace(/^&gt;\s?/, "")));
        i += 1;
      }
      blocks.push(`<blockquote class="acad-quote">${qLines.join("<br />")}</blockquote>`);
      continue;
    }

    // Unordered list
    if (/^[-*+]\s+/.test(trimmed)) {
      const liItems = [];
      while (i < lines.length && /^[-*+]\s+/.test(lines[i].trim())) {
        liItems.push(`<li>${formatTexProseAndInlineMarkdown(lines[i].trim().replace(/^[-*+]\s+/, ""))}</li>`);
        i += 1;
      }
      blocks.push(`<ul class="acad-list">${liItems.join("")}</ul>`);
      continue;
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const liItems = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        liItems.push(`<li>${formatTexProseAndInlineMarkdown(lines[i].trim().replace(/^\d+\.\s+/, ""))}</li>`);
        i += 1;
      }
      blocks.push(`<ol class="acad-list">${liItems.join("")}</ol>`);
      continue;
    }

    // Paragraph (coalesce contiguous non-empty prose lines)
    const pLines = [];
    while (i < lines.length) {
      const cur = lines[i].trim();
      if (
        !cur ||
        /^@@ACAD_TOK_\d+@@$/.test(cur) ||
        /^#{1,4}\s+/.test(cur) ||
        cur.startsWith("&gt;") ||
        /^[-*+]\s+/.test(cur) ||
        /^\d+\.\s+/.test(cur)
      ) {
        break;
      }
      pLines.push(formatTexProseAndInlineMarkdown(cur));
      i += 1;
    }
    const paraCls = kind === "title" ? "acad-title" : kind === "heading" ? "acad-heading" : "acad-p";
    blocks.push(`<p class="${paraCls}">${pLines.join(" ")}</p>`);
  }

  return blocks.join("");
}

export function renderAcademicText(rawText, options = {}) {
  const input = String(rawText ?? "").trim();
  if (!input) return "";

  const kind = String(options.kind || "paragraph");
  const katexObj = options.katex || (typeof globalThis !== "undefined" ? globalThis.katex : null);

  const preprocessed = preprocessTexLists(input);
  const { text: tokenized, tokens } = extractMathAndCode(preprocessed, katexObj);
  const escaped = escapeHtml(tokenized);
  const html = restoreTokens(buildTyporaBlocks(escaped, kind), tokens);
  return `<div class="acad-prose acad-kind-${escapeHtml(kind)}">${html}</div>`;
}
