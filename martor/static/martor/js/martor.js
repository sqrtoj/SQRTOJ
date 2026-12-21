/*
 * Martor markdown editor for SQRTOJ.
 * Upstream: https://github.com/agusmakmun/django-markdown-editor (GPL-3.0)
 */

(function ($) {
  "use strict";

  if (!$) {
    $ =
      typeof window !== "undefined" && window.django && window.django.jQuery
        ? window.django.jQuery
        : typeof window !== "undefined" && window.jQuery
        ? window.jQuery
        : typeof jQuery !== "undefined"
        ? jQuery
        : null;
  }

  if (!$) {
    if (typeof console !== "undefined" && console.warn) {
      console.warn("[Martor] jQuery is not loaded. Martor initialization skipped.");
    }
    return;
  }

  const Martor = window.Martor || {
    version: "1.4.9-sqrtoj",
    debug: false,
    instances: {},

    get(fieldName) {
      return this.instances[fieldName] || null;
    },

    getAll() {
      return Object.values(this.instances);
    },

    refreshAll() {
      this.getAll().forEach((instance) => instance.refreshPreview());
    },
  };
  window.Martor = Martor;

  const MartorLogger = {
    _log(level, fieldName, message, extra) {
      if (level === "debug" && !Martor.debug) {
        return;
      }
      const prefix = `[Martor${fieldName ? ":" + fieldName : ""}]`;
      const logFn = console[level] || console.log;
      if (extra !== undefined) {
        logFn(prefix, message, extra);
      } else {
        logFn(prefix, message);
      }
    },
    debug(fieldName, msg, extra) {
      this._log("debug", fieldName, msg, extra);
    },
    info(fieldName, msg, extra) {
      this._log("info", fieldName, msg, extra);
    },
    warn(fieldName, msg, extra) {
      this._log("warn", fieldName, msg, extra);
    },
    error(fieldName, msg, extra) {
      this._log("error", fieldName, msg, extra);
    },
  };

  const CookieHelper = {
    getCookie(name) {
      if (!document.cookie) {
        return null;
      }
      const cookies = document.cookie.split(";");
      for (let i = 0; i < cookies.length; i++) {
        const cookie = cookies[i].trim();
        if (cookie.startsWith(name + "=")) {
          return decodeURIComponent(cookie.substring(name.length + 1));
        }
      }
      return null;
    },
    getCsrfToken() {
      return this.getCookie("csrftoken") || "";
    },
  };

  const ThemeManager = {
    getThemePreference() {
      const theme = (
        (document.body && document.body.getAttribute("data-theme")) ||
        (document.documentElement && document.documentElement.getAttribute("data-theme")) ||
        ""
      ).toLowerCase();
      return ["dark", "light", "auto"].includes(theme) ? theme : "";
    },

    parseColorLuminance(color) {
      if (!color) {
        return null;
      }
      const trimmed = color.trim().toLowerCase();
      let r;
      let g;
      let b;
      const hexMatch = trimmed.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/);
      if (hexMatch) {
        const hex = hexMatch[1];
        if (hex.length === 3) {
          r = parseInt(hex[0] + hex[0], 16);
          g = parseInt(hex[1] + hex[1], 16);
          b = parseInt(hex[2] + hex[2], 16);
        } else {
          r = parseInt(hex.slice(0, 2), 16);
          g = parseInt(hex.slice(2, 4), 16);
          b = parseInt(hex.slice(4, 6), 16);
        }
        return 0.299 * r + 0.587 * g + 0.114 * b;
      }
      const rgbMatch = trimmed.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/);
      if (rgbMatch) {
        r = parseInt(rgbMatch[1], 10);
        g = parseInt(rgbMatch[2], 10);
        b = parseInt(rgbMatch[3], 10);
        return 0.299 * r + 0.587 * g + 0.114 * b;
      }
      return null;
    },

    hasDarkStylesheet() {
      const links = document.querySelectorAll('link[rel="stylesheet"][href]');
      for (let i = 0; i < links.length; i++) {
        const link = links[i];
        const href = (link.getAttribute("href") || "").toLowerCase();
        if (
          href.indexOf("/dark/style") === -1 &&
          href.indexOf("dark/style") === -1 &&
          href.indexOf("/dark/") === -1
        ) {
          continue;
        }
        const media = link.media || "";
        if (!media || !window.matchMedia || window.matchMedia(media).matches) {
          return true;
        }
      }
      return false;
    },

    isDarkMode() {
      const preference = this.getThemePreference();
      if (preference === "dark") {
        return true;
      }
      if (preference === "light") {
        return false;
      }
      if (this.hasDarkStylesheet()) {
        return true;
      }
      if (typeof window !== "undefined" && window.getComputedStyle) {
        const root = window.getComputedStyle(document.documentElement);
        const canvas = (root.getPropertyValue("--color-canvas") || "").trim().toLowerCase();
        const canvasLum = this.parseColorLuminance(canvas);
        if (canvasLum !== null) {
          return canvasLum < 128;
        }
        const text = (root.getPropertyValue("--color-text") || "").trim().toLowerCase();
        if (text === "#f7efe4" || text === "#f4ebdd" || text === "#f8f8f8") {
          return true;
        }
      }
      return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    },

    applyTheme($container, editor) {
      if (this.isDarkMode()) {
        $container.addClass("martor-theme-dark");
        $container.removeClass("inverted");
        $container.find(".ui, .button, .buttons").removeClass("inverted");
        editor.setTheme("ace/theme/twilight");
      } else {
        $container.removeClass("martor-theme-dark");
        $container.removeClass("inverted");
        $container.find(".ui, .button, .buttons").removeClass("inverted");
        editor.setTheme("ace/theme/github");
      }
    },

    bindAutoThemeListener(callback) {
      const scheme = window.matchMedia?.("(prefers-color-scheme: dark)");
      scheme?.addEventListener("change", callback);
      let observer;
      if (typeof MutationObserver !== "undefined") {
        observer = new MutationObserver((mutations) => {
          for (let i = 0; i < mutations.length; i++) {
            if (mutations[i].attributeName === "data-theme") {
              callback();
              break;
            }
          }
        });
        if (document.documentElement) {
          observer.observe(document.documentElement, {
            attributes: true,
            attributeFilter: ["data-theme"],
          });
        }
        if (document.body) {
          observer.observe(document.body, {
            attributes: true,
            attributeFilter: ["data-theme"],
          });
        }
      }
      return () => {
        scheme?.removeEventListener("change", callback);
        observer?.disconnect();
      };
    },
  };

  const ConfigParser = {
    parse($textarea) {
      const defaults = {
        imgur: "true",
        mention: "false",
        living: "false",
        hljs: "true",
      };
      const rawConfig = $textarea.data("enable-configs");
      if (!rawConfig) {
        return defaults;
      }
      if (typeof rawConfig === "object") {
        return { ...defaults, ...rawConfig };
      }
      try {
        const parsed = JSON.parse(String(rawConfig).replace(/'/g, '"'));
        return { ...defaults, ...parsed };
      } catch (error) {
        MartorLogger.warn("", "Failed to parse data-enable-configs JSON, using defaults:", error);
        return defaults;
      }
    },
  };

  const MarkdownFormatter = {
    wrapInline(editor, { emptyText, emptyCursorColOffset, openTag, closeTag }) {
      const originalRange = editor.getSelectionRange();
      if (editor.selection.isEmpty()) {
        const curpos = editor.getCursorPosition();
        editor.session.insert(curpos, emptyText);
        editor.focus();
        editor.selection.moveTo(curpos.row, curpos.column + emptyCursorColOffset);
      } else {
        const selectedText = editor.session.getTextRange(originalRange);
        editor.session.replace(originalRange, openTag + selectedText + closeTag);
        originalRange.end.column += openTag.length + closeTag.length;
        editor.focus();
        editor.selection.setSelectionRange(originalRange);
      }
    },

    insertBlock(editor, { emptyText, emptyCursorOffset, wrapText, moveCursorOffset }) {
      const originalRange = editor.getSelectionRange();
      if (editor.selection.isEmpty()) {
        const curpos = editor.getCursorPosition();
        editor.session.insert(curpos, emptyText);
        editor.focus();
        editor.selection.moveTo(
          curpos.row + emptyCursorOffset.row,
          curpos.column + emptyCursorOffset.col,
        );
      } else {
        const selectedText = editor.session.getTextRange(originalRange);
        editor.session.replace(originalRange, wrapText(selectedText));
        editor.focus();
        editor.selection.moveTo(
          originalRange.end.row + moveCursorOffset.row,
          originalRange.end.column + moveCursorOffset.col,
        );
      }
    },

    bold(editor) {
      this.wrapInline(editor, {
        emptyText: " **** ",
        emptyCursorColOffset: 3,
        openTag: "**",
        closeTag: "**",
      });
    },

    italic(editor) {
      this.wrapInline(editor, {
        emptyText: " ** ",
        emptyCursorColOffset: 2,
        openTag: "*",
        closeTag: "*",
      });
    },

    strikethrough(editor) {
      this.wrapInline(editor, {
        emptyText: " ~~~~ ",
        emptyCursorColOffset: 3,
        openTag: "~~",
        closeTag: "~~",
      });
    },

    code(editor) {
      this.wrapInline(editor, {
        emptyText: " `` ",
        emptyCursorColOffset: 2,
        openTag: "`",
        closeTag: "`",
      });
    },

    inlineMath(editor) {
      this.wrapInline(editor, {
        emptyText: "~~",
        emptyCursorColOffset: 1,
        openTag: "~",
        closeTag: "~",
      });
    },

    displayMath(editor) {
      this.wrapInline(editor, {
        emptyText: "$$$$",
        emptyCursorColOffset: 2,
        openTag: "$$",
        closeTag: "$$",
      });
    },

    horizontal(editor) {
      this.insertBlock(editor, {
        emptyText: "\n\n----------\n\n",
        emptyCursorOffset: { row: 4, col: 10 },
        wrapText: (text) => "\n\n----------\n\n" + text,
        moveCursorOffset: { row: 4, col: 10 },
      });
    },

    h1(editor) {
      this.insertBlock(editor, {
        emptyText: "\n\n# ",
        emptyCursorOffset: { row: 2, col: 2 },
        wrapText: (text) => "\n\n# " + text + "\n",
        moveCursorOffset: { row: 2, col: 2 },
      });
    },

    h2(editor) {
      this.insertBlock(editor, {
        emptyText: "\n\n## ",
        emptyCursorOffset: { row: 2, col: 3 },
        wrapText: (text) => "\n\n## " + text + "\n",
        moveCursorOffset: { row: 2, col: 3 },
      });
    },

    h3(editor) {
      this.insertBlock(editor, {
        emptyText: "\n\n### ",
        emptyCursorOffset: { row: 2, col: 4 },
        wrapText: (text) => "\n\n### " + text + "\n",
        moveCursorOffset: { row: 2, col: 4 },
      });
    },

    codeBlock(editor, language = "") {
      this.wrapBlock(editor, (text) => {
        const ticks = text.match(/`+/g) || [];
        const width = ticks.reduce((max, run) => Math.max(max, run.length + 1), 3);
        const fence = "`".repeat(width);
        return fence + language + "\n" + text + "\n" + fence;
      }, 1, 0);
    },

    spoiler(editor) {
      this.wrapBlock(editor, (text) => text.split("\n").map((line) => ">! " + line).join("\n"), 0, 3);
    },

    wrapBlock(editor, format, row, column) {
      const range = editor.getSelectionRange();
      const selected = editor.session.getTextRange(range).replace(/\r\n?/g, "\n");
      const before = editor.session.getLine(range.start.row).slice(0, range.start.column);
      const after = editor.session.getLine(range.end.row).slice(range.end.column);
      const prefix = before ? "\n\n" : range.start.row > 0 ? "\n" : "";
      const suffix = after ? "\n\n" : "\n";
      const block = format(selected.replace(/\n$/, ""));
      editor.session.replace(range, prefix + block + suffix);
      const top = range.start.row + prefix.length;
      editor.clearSelection();
      if (selected) {
        const lines = block.split("\n");
        editor.moveCursorTo(top + lines.length - 1, lines[lines.length - 1].length);
      } else {
        editor.moveCursorTo(top + row, column);
      }
      editor.focus();
    },

    latex(editor) {
      this.insertBlock(editor, {
        emptyText: "\n\n<latex>\n\n</latex>\n",
        emptyCursorOffset: { row: 3, col: 7 },
        wrapText: (text) => "\n\n<latex>\n" + text + "\n</latex>\n",
        moveCursorOffset: { row: 3, col: 6 },
      });
    },

    blockquote(editor) {
      this.insertBlock(editor, {
        emptyText: "\n\n> \n",
        emptyCursorOffset: { row: 2, col: 2 },
        wrapText: (text) => "\n\n> " + text + "\n",
        moveCursorOffset: { row: 2, col: 2 },
      });
    },

    unorderedList(editor) {
      this.insertBlock(editor, {
        emptyText: "\n\n* ",
        emptyCursorOffset: { row: 2, col: 2 },
        wrapText: (text) => "\n\n* " + text,
        moveCursorOffset: { row: 2, col: 2 },
      });
    },

    orderedList(editor) {
      this.insertBlock(editor, {
        emptyText: "\n\n1. ",
        emptyCursorOffset: { row: 2, col: 3 },
        wrapText: (text) => "\n\n1. " + text,
        moveCursorOffset: { row: 2, col: 3 },
      });
    },

    link(editor) {
      const originalRange = editor.getSelectionRange();
      if (editor.selection.isEmpty()) {
        const curpos = editor.getCursorPosition();
        editor.session.insert(curpos, " [](https://) ");
        editor.focus();
        editor.selection.moveTo(curpos.row, curpos.column + 2);
      } else {
        const selectedText = editor.session.getTextRange(originalRange);
        editor.session.replace(originalRange, "[" + selectedText + "](https://) ");
        editor.focus();
        editor.selection.moveTo(originalRange.end.row, originalRange.end.column + 10);
      }
    },

    imageLink(editor, imageData) {
      if (typeof imageData === "undefined") {
        const originalRange = editor.getSelectionRange();
        if (editor.selection.isEmpty()) {
          const curpos = editor.getCursorPosition();
          editor.session.insert(curpos, " ![](https://)");
          editor.focus();
          editor.selection.moveTo(curpos.row, curpos.column + 3);
        } else {
          const selectedText = editor.session.getTextRange(originalRange);
          editor.session.replace(originalRange, "![" + selectedText + "](https://)");
          editor.focus();
          editor.selection.moveTo(originalRange.end.row, originalRange.end.column + 11);
        }
      } else {
        const imageName = (imageData && typeof imageData.name === "string") ? imageData.name : "";
        const imageLink = (imageData && imageData.link) || "";
        const curpos = editor.getCursorPosition();
        editor.session.insert(curpos, "![" + imageName + "](" + imageLink + ")");
        editor.focus();
        editor.selection.moveTo(curpos.row, curpos.column + imageName.length + 2);
      }
    },

    mention(editor) {
      const originalRange = editor.getSelectionRange();
      if (editor.selection.isEmpty()) {
        const curpos = editor.getCursorPosition();
        editor.session.insert(curpos, " [user:]");
        editor.focus();
        editor.selection.moveTo(curpos.row, curpos.column + 7);
      } else {
        const selectedText = editor.session.getTextRange(originalRange);
        editor.session.replace(originalRange, "[user:" + selectedText + "]");
        editor.focus();
        editor.selection.moveTo(originalRange.end.row, originalRange.end.column + 6);
      }
    },
  };

  const COMMAND_DEFINITIONS = [
    {
      name: "markdownToBold",
      bindKey: { win: "Ctrl-B", mac: "Command-B" },
      selector: ".markdown-bold",
      action: (editor) => MarkdownFormatter.bold(editor),
    },
    {
      name: "markdownToItalic",
      bindKey: { win: "Ctrl-I", mac: "Command-I" },
      selector: ".markdown-italic",
      action: (editor) => MarkdownFormatter.italic(editor),
    },
    {
      name: "markdownToStrikethrough",
      bindKey: { win: "Ctrl-Shift-S", mac: "Command-Option-S" },
      selector: ".markdown-strikethrough",
      action: (editor) => MarkdownFormatter.strikethrough(editor),
    },
    {
      name: "markdownToHorizontal",
      bindKey: { win: "Ctrl-H", mac: "Command-H" },
      selector: ".markdown-horizontal",
      action: (editor) => MarkdownFormatter.horizontal(editor),
    },
    {
      name: "markdownToH1",
      bindKey: { win: "Ctrl-Alt-1", mac: "Command-Option-1" },
      selector: ".markdown-h1",
      action: (editor) => MarkdownFormatter.h1(editor),
    },
    {
      name: "markdownToH2",
      bindKey: { win: "Ctrl-Alt-2", mac: "Command-Option-2" },
      selector: ".markdown-h2",
      action: (editor) => MarkdownFormatter.h2(editor),
    },
    {
      name: "markdownToH3",
      bindKey: { win: "Ctrl-Alt-3", mac: "Command-Option-3" },
      selector: ".markdown-h3",
      action: (editor) => MarkdownFormatter.h3(editor),
    },
    {
      name: "markdownToPre",
      bindKey: { win: "Ctrl-Alt-P", mac: "Command-Option-P" },
      selector: ".markdown-pre",
      action: (editor) => MarkdownFormatter.codeBlock(editor),
    },
    {
      name: "markdownCpp",
      selector: ".markdown-cpp",
      action: (editor) => MarkdownFormatter.codeBlock(editor, "cpp"),
    },
    {
      name: "markdownPython",
      selector: ".markdown-python",
      action: (editor) => MarkdownFormatter.codeBlock(editor, "python"),
    },
    {
      name: "markdownSpoiler",
      bindKey: { win: "Ctrl-Alt-S", mac: "Command-Option-Shift-S" },
      selector: ".markdown-spoiler",
      action: (editor) => MarkdownFormatter.spoiler(editor),
    },
    {
      name: "markdownToCode",
      bindKey: { win: "Ctrl-Alt-C", mac: "Command-Option-C" },
      selector: ".markdown-code",
      action: (editor) => MarkdownFormatter.code(editor),
    },
    {
      name: "markdownToInlineMath",
      bindKey: { win: "Ctrl-Alt-I", mac: "Command-Option-M" },
      selector: ".markdown-inline-math",
      action: (editor) => MarkdownFormatter.inlineMath(editor),
    },
    {
      name: "markdownToDisplayMath",
      bindKey: { win: "Ctrl-Alt-D", mac: "Command-Option-D" },
      selector: ".markdown-display-math",
      action: (editor) => MarkdownFormatter.displayMath(editor),
    },
    {
      name: "markdownToLatex",
      bindKey: { win: "Ctrl-Alt-L", mac: "Command-Option-L" },
      selector: ".markdown-latex",
      action: (editor) => MarkdownFormatter.latex(editor),
    },
    {
      name: "markdownToBlockQuote",
      bindKey: { win: "Ctrl-Q", mac: "Command-Q" },
      selector: ".markdown-blockquote",
      action: (editor) => MarkdownFormatter.blockquote(editor),
    },
    {
      name: "markdownToUnorderedList",
      bindKey: { win: "Ctrl-U", mac: "Command-U" },
      selector: ".markdown-unordered-list",
      action: (editor) => MarkdownFormatter.unorderedList(editor),
    },
    {
      name: "markdownToOrderedList",
      bindKey: { win: "Ctrl-Shift-O", mac: "Command-Option-O" },
      selector: ".markdown-ordered-list",
      action: (editor) => MarkdownFormatter.orderedList(editor),
    },
    {
      name: "markdownToLink",
      bindKey: { win: "Ctrl-L", mac: "Command-L" },
      selector: ".markdown-link",
      action: (editor) => MarkdownFormatter.link(editor),
    },
    {
      name: "markdownToImageLink",
      bindKey: { win: "Ctrl-Shift-I", mac: "Command-Option-I" },
      selector: ".markdown-image-link",
      action: (editor, data) => MarkdownFormatter.imageLink(editor, data),
    },
  ];

  const MENTION_COMMAND = {
    name: "markdownToMention",
    bindKey: { win: "Ctrl-M", mac: "Command-M" },
    selector: ".markdown-direct-mention",
    action: (editor) => MarkdownFormatter.mention(editor),
  };

  class MartorEditor {
    constructor($container) {
      this.$container = $container;
      this.fieldName = $container.data("field-name");
      const $scopedTextarea = $container.find("#id_" + this.fieldName);
      this.$textarea = $scopedTextarea.length
        ? $scopedTextarea
        : $container.find("textarea").first();
      if (!this.$textarea.length) {
        this.$textarea = $("#id_" + this.fieldName);
      }
      this.editorId = "martor-" + this.fieldName;

      const $editorEl = $container.find("#" + this.editorId);
      if (!$editorEl.length) {
        MartorLogger.warn(this.fieldName, `Editor container #${this.editorId} not found.`);
        return;
      }

      this.listeners = new AbortController();
      this.editor = ace.edit($editorEl.get(0));
      try {
        this.config = ConfigParser.parse(this.$textarea);
        this.init();
      } catch (error) {
        this.destroy();
        throw error;
      }
    }

    init() {
      this.initAceOptions();
      this.initTheme();
      this.initMentionCompleter();
      this.initResize();
      this.initTabsAndPreview();
      this.initCommandsAndToolbar();
      this.initUploads();
      this.initFullscreen();
      this.initHelpGuide();

      const initialValue = this.$textarea.val();
      if (initialValue) {
        this.editor.setValue(initialValue, -1);
      }
      this.initContentSync();
      this.initFieldAttributes();

      MartorLogger.debug(this.fieldName, "Initialized with config:", this.config);
    }

    initAceOptions() {
      this.editor.getSession().setMode("ace/mode/markdown");
      this.editor.getSession().setUseWrapMode(true);
      this.editor.$blockScrolling = Infinity; // ace emits console warnings without this
      this.editor.renderer.setScrollMargin(10, 10);
      this.editor.setAutoScrollEditorIntoView(true);
      this.editor.setShowPrintMargin(false);
      this.editor.setOptions({
        enableBasicAutocompletion: true,
        enableLiveAutocompletion: true,
        enableMultiselect: false,
      });

      if (this.config.living === "true") {
        this.$container.addClass("enable-living");
      }
    }

    initTheme() {
      ThemeManager.applyTheme(this.$container, this.editor);
      this.unbindTheme = ThemeManager.bindAutoThemeListener(() => {
        ThemeManager.applyTheme(this.$container, this.editor);
      });
    }

    initMentionCompleter() {
      if (this.config.mention !== "true") {
        this.editor.completers = [];
        return;
      }

      const searchUrl = this.$textarea.data("search-users-url");
      const mentionWordCompleter = {
        getCompletions: (editor, session, pos, prefix, callback) => {
          const token = session.getTokenAt(pos.row, pos.column);
          if (!token || !token.value) {
            callback(null, []);
            return;
          }

          const tokens = token.value.split(/\s+/);
          const lastToken = tokens[tokens.length - 1];

          if (lastToken && lastToken.startsWith("[user:")) {
            // strip '[user:' and trailing ']'
            const usernameQuery = lastToken.slice(6).replace(/\]$/, "");
            if (!searchUrl) {
              callback(null, []);
              return;
            }

            $.ajax({
              url: searchUrl,
              data: {
                username: usernameQuery,
              },
              success: (response) => {
                if (response && response.status === 200 && Array.isArray(response.data)) {
                  const suggestions = response.data.map((user) => ({
                    caption: user.username,
                    value: user.username,
                    meta: "username",
                  }));
                  callback(null, suggestions);
                } else {
                  callback(null, []);
                }
              },
              error: (xhr, status, error) => {
                MartorLogger.error(this.fieldName, "Mention search request failed:", error);
                callback(null, []);
              },
            });
          } else {
            callback(null, []);
          }
        },
      };

      this.editor.completers = [mentionWordCompleter];
    }

    initFieldAttributes() {
      const textarea = this.$textarea[0];
      textarea.style.display = "none";
      const input = this.editor.textInput.getElement();
      const label = textarea.labels && textarea.labels[0];
      input.setAttribute("aria-label", label ? label.textContent.trim() : this.editor.container.dataset.label);
      for (const name of ["aria-invalid", "aria-describedby"]) {
        if (textarea.hasAttribute(name)) input.setAttribute(name, textarea.getAttribute(name));
      }
      if (textarea.required) {
        input.setAttribute("aria-required", "true");
        textarea.addEventListener("invalid", (event) => {
          event.preventDefault();
          input.setAttribute("aria-invalid", "true");
          if (!this.split) this.$container.find('[role="tab"]').first().trigger("click");
          this.editor.focus();
          this.$container.find(".upload-error").text(textarea.validationMessage);
          this.editor.once("change", () => {
            this.$container.find(".upload-error").empty();
            input.removeAttribute("aria-invalid");
          });
        }, { signal: this.listeners.signal });
      }
      if (label) {
        label.addEventListener("click", (event) => {
          event.preventDefault();
          if (!this.split) this.$container.find('[role="tab"]').first().trigger("click");
          this.editor.focus();
        }, { signal: this.listeners.signal });
      }

      // Let Tab move through the form even though Ace binds it to indentation.
      this.editor.container.addEventListener("keydown", (event) => {
        if (event.key === "Tab" && !this.editor.completer?.activated) event.stopPropagation();
        if (event.key === "Escape" && !this.editor.completer?.activated) {
          const dialog = this.$container.find(".martor-fullscreen")[0];
          if (dialog.open) dialog.close();
          else this.$container.find('.martor-toolbar [tabindex="0"]').first().trigger("focus");
          event.preventDefault();
          event.stopPropagation();
        }
      }, true);
    }

    initResize() {
      const $editorEl = this.$container.find("#" + this.editorId);
      if ($.fn.resizable) {
        $editorEl.resizable({
          direction: "bottom",
          stop: () => {
            this.editor.resize();
          },
        });
      }

      const $expandBtn = this.$container.find(".expand-editor");
      $expandBtn.on("click", () => {
        const currentHeight = $editorEl.height() || 200;
        $editorEl.css("height", currentHeight + 150 + "px");
        this.editor.resize();
      });
    }

    initContentSync() {
      this.editor.on("change", () => {
        this.$textarea.val(this.editor.getValue());
      });
    }

    initTabsAndPreview() {
      const $tabs = this.$container.find('[role="tab"]');
      const $panels = this.$container.find('[role="tabpanel"]');
      const section = this.$container.find(".section-martor")[0];
      const tablist = section.querySelector(".tab-martor-menu");
      const split = section.querySelector(".martor-split-toggle");
      const preview = this.$container.find(".martor-preview")[0];
      this.preview = preview;
      this.feedback = section.querySelector(".martor-preview-feedback [role=status]");
      this.retry = section.querySelector(".martor-retry");
      this.retry.addEventListener("click", () => {
        preview.focus({preventScroll: true});
        this.refreshPreview();
      });
      let selected = 0;
      let preferSplit = this.config.living === "true";
      let wide = false;
      const render = () => {
        this.split = preferSplit && wide;
        section.classList.toggle("martor-split", this.split);
        tablist.hidden = this.split;
        split.hidden = !wide;
        split.setAttribute("aria-pressed", String(this.split));
        $tabs.attr({ "aria-selected": "false", tabindex: -1 });
        $tabs.eq(selected).attr({ "aria-selected": "true", tabindex: 0 });
        $panels.attr("role", this.split ? "group" : "tabpanel");
        $panels.each((index, panel) => { panel.hidden = !this.split && index !== selected; });
        if (!$panels[0].hidden) this.editor.resize();
        if (!$panels[1].hidden) this.refreshPreview();
        else this.cancelPreview();
      };

      // Arrow keys only move focus. Activation requests the server render.
      $tabs.on("keydown", (event) => {
        const current = $tabs.index(event.currentTarget);
        const next = { ArrowLeft: 1 - current, ArrowRight: 1 - current, Home: 0, End: 1 }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        $tabs.attr("tabindex", -1).eq(next).attr("tabindex", 0).trigger("focus");
      });
      $tabs.on("click", (event) => {
        selected = $tabs.index(event.currentTarget);
        preferSplit = false;
        render();
      });
      split.addEventListener("click", () => {
        preferSplit = !this.split;
        selected = 0;
        render();
      });

      section.classList.add("martor-ready");
      if (window.ResizeObserver) {
        this.resizeObserver = new ResizeObserver(([entry]) => {
          const width = entry.contentRect.width;
          if (!width) return;
          const next = width >= 48 * parseFloat(getComputedStyle(document.documentElement).fontSize);
          if (wide !== next) {
            const restore = document.activeElement === split;
            wide = next;
            if (this.split && !wide && $panels[1].contains(document.activeElement)) selected = 1;
            render();
            if (restore && split.hidden) $tabs.eq(selected).trigger("focus");
          }
          if (!$panels[0].hidden) this.editor.resize();
        });
        this.resizeObserver.observe(section);
      }
      this.editor.on("change", () => {
        if (!this.split && selected === 0) return;
        this.cancelPreview();
        // Ace emits remove and insert separately when replacing a selection.
        // Only clear a preview if the draft is still empty after both events.
        this.previewTimer = setTimeout(() => this.refreshPreview(), this.$textarea.val().trim() ? 600 : 0);
      });
    }

    destroy() {
      if (this.preview) this.cancelPreview();
      this.listeners.abort();
      this.unbindTheme?.();
      this.resizeObserver?.disconnect();
      this.editor.destroy();
      this.$container.removeData("martor");
      delete Martor.instances[this.fieldName];
    }

    cancelPreview() {
      clearTimeout(this.previewTimer);
      const request = this.previewRequest;
      this.previewRequest = null;
      if (request) request.abort();
      this.preview.removeAttribute("aria-busy");
      this.feedback.textContent = "";
      this.retry.hidden = true;
    }

    refreshPreview() {
      const previewUrl = this.$textarea.data("markdownfy-url") || this.$textarea.data("markdownify-url");
      const value = this.$textarea.val();
      const preview = this.preview;
      if (!preview.isConnected || preview.closest("[hidden]")) return;
      if (this.previewRequest && this.requestedValue === value) return;
      this.cancelPreview();
      if (this.previewValue === value) return;

      const showError = () => {
        this.feedback.textContent = this.previewValue?.trim() ? this.feedback.dataset.stale : this.feedback.dataset.error;
        this.retry.hidden = false;
      };
      const replacePreview = (html) => {
        window.MathJax?.typesetClear?.([preview]);
        this.previewValue = value;
        this.feedback.textContent = "";
        if (!html.trim()) {
          preview.textContent = preview.dataset.empty;
          return;
        }
        preview.innerHTML = html;
        $(document).trigger("martor:preview", [$(preview)]);
        if (this.config.hljs === "true" && typeof hljs !== "undefined") {
          preview.querySelectorAll("pre").forEach((block) => hljs.highlightBlock(block));
        }
      };
      if (!value.trim()) return replacePreview("");
      if (!previewUrl || !navigator.onLine) return showError();
      this.feedback.textContent = this.feedback.dataset.loading;
      preview.setAttribute("aria-busy", "true");
      this.requestedValue = value;
      const request = $.ajax({
        url: previewUrl,
        method: "POST",
        data: { content: value, csrfmiddlewaretoken: CookieHelper.getCsrfToken() },
        dataType: "html",
        timeout: 15000,
      });
      this.previewRequest = request;
      request.done((html, status, xhr) => {
        if (this.previewRequest !== request || !preview.isConnected || this.$textarea.val() !== value) return;
        // A login redirect or a full error page is not a Markdown fragment.
        if (typeof html !== "string" || !/^text\/html\b/i.test(xhr.getResponseHeader("Content-Type")) ||
            /<(!doctype\s+html|html|body|head)\b/i.test(html)) return showError();
        replacePreview(html);
      }).fail((xhr, status) => {
        if (this.previewRequest === request && status !== "abort") showError();
      }).always(() => {
        if (this.previewRequest !== request) return;
        this.previewRequest = null;
        this.requestedValue = null;
        preview.removeAttribute("aria-busy");
      });
    }

    initToolbarNavigation() {
      const toolbar = this.$container.find(".martor-toolbar")[0];
      const controls = () => Array.from(toolbar.querySelectorAll(":scope > button:enabled, summary"));
      function select(item) {
        controls().forEach((control) => { control.tabIndex = control === item ? 0 : -1; });
      }
      select(controls()[0]);
      toolbar.addEventListener("focusin", (event) => {
        if (controls().includes(event.target)) select(event.target);
      });
      toolbar.querySelectorAll("details").forEach((group) => {
        group.addEventListener("focusout", (event) => {
          if (!group.contains(event.relatedTarget)) group.open = false;
        });
        group.addEventListener("toggle", () => {
          if (!group.open) return;
          const menu = group.querySelector(".menu");
          const bounds = toolbar.getBoundingClientRect();
          const offset = group.getBoundingClientRect().left - bounds.left;
          menu.style.left = Math.min(0, bounds.width - offset - menu.offsetWidth) + "px";
        });
      });
      toolbar.addEventListener("keydown", (event) => {
        const group = event.target.closest("details");
        if (event.key === "Escape" && group?.open) {
          event.preventDefault();
          group.open = false;
          group.querySelector("summary").focus();
          return;
        }
        const vertical = group && ["ArrowUp", "ArrowDown"].includes(event.key);
        if (vertical) group.open = true;
        const items = vertical ? Array.from(group.querySelectorAll("button")) : controls();
        const current = items.indexOf(vertical ? event.target : group?.querySelector("summary") || event.target);
        const next = { ArrowLeft: current - 1, ArrowRight: current + 1, Home: 0, End: items.length - 1,
          ArrowUp: current <= 0 ? items.length - 1 : current - 1, ArrowDown: current + 1 }[event.key];
        if (next === undefined || (!vertical && ["ArrowUp", "ArrowDown"].includes(event.key))) return;
        event.preventDefault();
        items[(next + items.length) % items.length].focus();
      });
    }

    initCommandsAndToolbar() {
      this.initToolbarNavigation();
      const commands = [...COMMAND_DEFINITIONS];
      if (this.config.mention === "true") {
        commands.push(MENTION_COMMAND);
      }

      commands.forEach((cmd) => {
        this.editor.commands.addCommand({
          name: cmd.name,
          bindKey: cmd.bindKey,
          exec: (editor) => cmd.action(editor),
          readOnly: true,
        });

        if (cmd.selector) {
          this.$container
            .find(cmd.selector)
            .on("click", () => {
              cmd.action(this.editor);
            });
        }
      });
    }

    initUploads() {
      const $button = this.$container.find(".markdown-image-upload");
      const $file = this.$container.find("input[data-markdown-upload]");
      if (this.config.imgur !== "true" || !$file.length) {
        $button.remove();
        $file.remove();
      } else {
        $button.on("click", () => $file[0].click());
        $file.on("change", () => {
          this.uploadImage($file[0].files[0]);
          $file.val("");
        });

        this.$container.get(0).addEventListener("paste", (event) => {
          const clipboardData = event.clipboardData;
          if (!clipboardData || !clipboardData.items) {
            return;
          }
          const imageItems = Object.values(clipboardData.items).filter(
            (item) => item.type && item.type.match(/^image\//),
          );
          if (imageItems.length === 1) {
            event.preventDefault();
            this.uploadImage(imageItems[0].getAsFile());
          }
        }, { signal: this.listeners.signal });
      }
    }

    uploadImage(imageFile) {
      if (!imageFile) {
        MartorLogger.warn(this.fieldName, "Upload aborted: No image file selected.");
        return;
      }

      const uploadUrl = this.$textarea.data("upload-url");
      if (!uploadUrl) {
        MartorLogger.error(this.fieldName, "Upload aborted: Missing data-upload-url.");
        return;
      }

      const form = new FormData();
      form.append("markdown-image-upload", imageFile);
      form.append("csrfmiddlewaretoken", CookieHelper.getCsrfToken());

      const $progress = this.$container.find(".upload-progress");
      const $error = this.$container.find(".upload-error");
      $progress.prop("hidden", false);
      $error.empty();

      $.ajax({
        url: uploadUrl,
        type: "POST",
        data: form,
        dataType: "json",
        contentType: false,
        processData: false,
      }).done((response) => {
        if (Number(response?.status) === 200) {
          MarkdownFormatter.imageLink(this.editor, response);
        } else {
          $error.text(response?.error || response?.reason || $error.data("message"));
        }
      }).fail((xhr) => {
        $error.text(xhr.responseJSON?.error || $error.data("message"));
      }).always(() => $progress.prop("hidden", true));
    }

    initFullscreen() {
      const dialog = this.$container.find(".martor-fullscreen")[0];
      const section = this.$container.find(".section-martor")[0];
      const $toggle = this.$container.find(".markdown-toggle-maximize");
      const setState = (expanded) => {
        $toggle.attr("aria-pressed", String(expanded));
        $toggle.find("i").toggleClass("fa-expand", !expanded).toggleClass("fa-compress", expanded);
        this.editor.resize();
        $toggle.trigger("focus");
      };
      $toggle.on("click", () => {
        if (dialog.open) return dialog.close();
        dialog.appendChild(section);
        dialog.showModal();
        setState(true);
      });
      dialog.addEventListener("close", () => {
        dialog.before(section);
        setState(false);
      });
    }

    initHelpGuide() {
      const dialog = this.$container.find(".modal-help-guide")[0];
      this.$container.find(".markdown-help").on("click", () => dialog.showModal());
      dialog.querySelector(".martor-close").addEventListener("click", () => dialog.close());
    }
  }

  $.fn.martor = function () {
    this.find(".martor").trigger("martor.init");

    return this.each(function () {
      const $container = $(this);
      if ($container.data("martor") || !window.ace?.edit) {
        return;
      }

      const editorInstance = new MartorEditor($container);
      $container.data("martor", editorInstance);
      if (editorInstance.fieldName) {
        Martor.instances[editorInstance.fieldName] = editorInstance;
      }
    });
  };

  $(function () {
    $(".main-martor").not("[data-deferred], [data-field-name*=-__prefix__-]").martor();
  });

  // Django updates ids and names, but leaves widget metadata and ARIA references unchanged.
  if (window.django && window.django.jQuery) {
    function syncInline(container) {
      const previous = container.dataset.fieldName;
      const name = container.querySelector("textarea[name]").name;
      if (previous === name) return;
      const $container = $(container);
      const instance = $container.data("martor");
      container.dataset.fieldName = name;
      $container.data("field-name", name);
      container.classList.replace("main-martor-" + previous, "main-martor-" + name);
      container.querySelector(".martor-field")?.classList.replace("martor-field-" + previous, "martor-field-" + name);
      for (const attribute of ["aria-controls", "aria-labelledby"]) {
        for (const node of container.querySelectorAll("[" + attribute + "]")) {
          node.setAttribute(attribute, node.getAttribute(attribute).replace(previous, name));
        }
      }
      if (instance) {
        delete Martor.instances[previous];
        instance.fieldName = name;
        instance.editorId = "martor-" + name;
        Martor.instances[name] = instance;
      }
    }

    const admin = window.django.jQuery(document);
    admin.on("formset:added", (event, row) => {
      const editors = $(row || event.target).find(".main-martor");
      editors.each((index, container) => syncInline(container));
      editors.not("[data-deferred]").martor();
    });
    admin.on("formset:removed", (event, row, prefix) => {
      $(row).find(".main-martor").each((index, container) => {
        Martor.get(container.dataset.fieldName)?.destroy();
      });
      // Django 3 renumbers the remaining fields after dispatching formset:removed.
      queueMicrotask(() => {
        const group = document.getElementById(prefix + "-group");
        group?.querySelectorAll(".main-martor").forEach(syncInline);
      });
    });
  }
})(
  typeof window !== "undefined" && window.jQuery
    ? window.jQuery
    : typeof jQuery !== "undefined"
    ? jQuery
    : null,
);
