(function () {
    function next(elem) {
        // Credit to John Resig for this function
        // taken from Pro JavaScript techniques
        do {
            elem = elem.nextSibling;
        } while (elem && elem.nodeType != 1);
        return elem;
    }

    function prev(elem) {
        // Credit to John Resig for this function
        // taken from Pro JavaScript techniques
        do {
            elem = elem.previousSibling;
        } while (elem && elem.nodeType != 1);
        return elem;
    }

    function parseColorLuminance(color) {
        if (!color) return null;
        var trimmed = color.trim().toLowerCase();
        var hexMatch = trimmed.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/);
        if (hexMatch) {
            var hex = hexMatch[1];
            var r, g, b;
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
        var rgbMatch = trimmed.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/);
        if (rgbMatch) {
            return 0.299 * parseInt(rgbMatch[1], 10) +
                0.587 * parseInt(rgbMatch[2], 10) +
                0.114 * parseInt(rgbMatch[3], 10);
        }
        return null;
    }

    function checkSiteIsDark() {
        var themeAttr = (
            (document.body && document.body.getAttribute('data-theme')) ||
            (document.documentElement && document.documentElement.getAttribute('data-theme')) ||
            ''
        ).toLowerCase();
        if (themeAttr === 'dark') return true;
        if (themeAttr === 'light') return false;

        var links = document.querySelectorAll('link[rel="stylesheet"][href]');
        for (var i = 0; i < links.length; i++) {
            var href = (links[i].getAttribute('href') || '').toLowerCase();
            if (href.indexOf('dark/style') !== -1 || href.indexOf('/dark/') !== -1) {
                var media = links[i].media || '';
                if (!media || !window.matchMedia || window.matchMedia(media).matches) {
                    return true;
                }
            }
        }

        if (window.getComputedStyle) {
            var canvas = window.getComputedStyle(document.documentElement).getPropertyValue('--color-canvas');
            var lum = parseColorLuminance(canvas);
            if (lum !== null) {
                return lum < 128;
            }
        }

        return !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
    }

    // iOS/iPadOS need special handling: iPadOS 13+ masquerades as "MacIntel",
    // so we also treat a touch-capable Mac as iPadOS.
    function isAppleTouchDevice() {
        var ua = navigator.userAgent || '';
        if (/iPad|iPhone|iPod/.test(ua)) return true;
        return navigator.platform === 'MacIntel' && (navigator.maxTouchPoints || 0) > 1;
    }

    function apply_widget(widget) {
        var div = widget.firstChild,
            textarea = next(widget),
            editor = ace.edit(div),
            mode = widget.getAttribute('data-mode'),
            theme = widget.getAttribute('data-theme'),
            default_light_theme = widget.getAttribute('data-default-light-theme'),
            default_dark_theme = widget.getAttribute('data-default-dark-theme'),
            wordwrap = widget.getAttribute('data-wordwrap'),
            toolbar = prev(widget),
            main_block = toolbar.parentNode;

        var fullscreenButton = toolbar.querySelector('.django-ace-max_min');
        var isFullscreen = false;
        var input = editor.textInput.getElement();
        var tabIndex = input.tabIndex;
        var label = textarea.labels && textarea.labels[0];
        var fieldName = textarea.getAttribute('aria-label') || (label && label.textContent.trim());
        if (label) {
            input.id = widget.id + '-input';
            label.htmlFor = input.id;
        }
        if (fieldName) input.setAttribute('aria-label', fieldName);
        if (textarea.hasAttribute('aria-invalid')) input.setAttribute('aria-invalid', textarea.getAttribute('aria-invalid'));
        var description = textarea.getAttribute('aria-describedby') || '';
        if (widget.dataset.exitHint) {
            var hint = document.createElement('span');
            hint.id = widget.id + '-hint';
            hint.className = 'django-ace-hint';
            hint.textContent = widget.dataset.exitHint;
            toolbar.prepend(hint);
            description = (description + ' ' + hint.id).trim();
        }
        if (description) input.setAttribute('aria-describedby', description);

        function minimizeMaximize() {
            isFullscreen = !isFullscreen;
            main_block.className = isFullscreen ? 'django-ace-editor-fullscreen' : 'django-ace-editor';
            fullscreenButton.setAttribute('aria-pressed', String(isFullscreen));
            editor.resize();
        }

        // Escape returns to the toolbar. Skip Ace for one Tab so its indentation
        // binding cannot send the keyboard back into the same field.
        main_block.addEventListener('keydown', function (event) {
            if (event.key !== 'Escape' || event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
            event.preventDefault();
            event.stopPropagation();
            if (isFullscreen) minimizeMaximize();
            if (event.target === input) input.tabIndex = -1;
            fullscreenButton.focus();
        });
        main_block.addEventListener('focusout', function (event) {
            if (isFullscreen && event.relatedTarget && !main_block.contains(event.relatedTarget)) {
                minimizeMaximize();
            }
        });
        window.addEventListener('resize', function () { editor.resize(); });

        // Reopening fullscreen from the toolbar must allow Tab into Ace again.
        fullscreenButton.hidden = false;
        fullscreenButton.addEventListener('blur', function () { input.tabIndex = tabIndex; });
        fullscreenButton.addEventListener('click', function () {
            input.tabIndex = tabIndex;
            minimizeMaximize();
        });

        var session = editor.getSession();
        session.setValue(textarea.value);
        // Preserve a selection made in the plain field while Ace was loading.
        if (textarea.selectionEnd) {
            editor.selection.setRange({
                start: session.doc.indexToPosition(textarea.selectionStart),
                end: session.doc.indexToPosition(textarea.selectionEnd)
            }, textarea.selectionDirection === 'backward');
        }

        // the editor is initially absolute positioned
        textarea.style.display = "none";

        // options
        if (mode) {
            editor.getSession().setMode('ace/mode/' + mode);
        }
        if (theme) {
            editor.setTheme("ace/theme/" + theme);
        } else {
            var setEditorTheme = function () {
                if (checkSiteIsDark()) {
                    editor.setTheme("ace/theme/" + default_dark_theme);
                    document.documentElement.classList.add('theme-dark');
                } else {
                    editor.setTheme("ace/theme/" + default_light_theme);
                    document.documentElement.classList.remove('theme-dark');
                }
            };

            setEditorTheme();

            if (window.matchMedia) {
                window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', setEditorTheme);
            }
            if (typeof MutationObserver !== 'undefined') {
                var themeObserver = new MutationObserver(function (mutations) {
                    for (var m = 0; m < mutations.length; m++) {
                        if (mutations[m].attributeName === 'data-theme') {
                            setEditorTheme();
                            break;
                        }
                    }
                });
                if (document.documentElement) {
                    themeObserver.observe(document.documentElement, {
                        attributes: true,
                        attributeFilter: ['data-theme']
                    });
                }
                if (document.body) {
                    themeObserver.observe(document.body, {
                        attributes: true,
                        attributeFilter: ['data-theme']
                    });
                }
            }
        }
        if (wordwrap == "true") {
            editor.getSession().setUseWrapMode(true);
        }

        editor.getSession().on('change', function () {
            textarea.value = editor.getSession().getValue();
        });

        editor.commands.addCommands([
            {
                name: 'Full screen',
                bindKey: {win: 'Ctrl-F11', mac: 'Command-F11'},
                exec: function (editor) {
                    minimizeMaximize();
                },
                readOnly: true // false if this command should not apply in readOnly mode
            },
            {
                name: 'submit',
                bindKey: {win: 'Ctrl+Enter', mac: 'Command+Enter'},
                exec: function (editor) {
                    if (textarea && textarea.form) {
                        textarea.form.requestSubmit();
                    }
                },
                readOnly: true
            },
            {
                name: "showKeyboardShortcuts",
                bindKey: {win: "Ctrl-Shift-/", mac: "Command-Shift-/"},
                exec: function (editor) {
                    ace.config.loadModule("ace/ext/keybinding_menu", function (module) {
                        module.init(editor);
                        editor.showKeyboardShortcuts();
                    });
                }
            },
            {
                name: "increaseFontSize",
                bindKey: "Ctrl-+",
                exec: function (editor) {
                    var size = parseInt(editor.getFontSize(), 10) || 12;
                    editor.setFontSize(size + 1);
                }
            },
            {
                name: "decreaseFontSize",
                bindKey: "Ctrl+-",
                exec: function (editor) {
                    var size = parseInt(editor.getFontSize(), 10) || 12;
                    editor.setFontSize(Math.max(size - 1, 1));
                }
            },
            {
                name: "resetFontSize",
                bindKey: "Ctrl+0",
                exec: function (editor) {
                    editor.setFontSize(12);
                }
            }
        ]);

        // iOS/iPadOS support: Safari auto-zooms when a focused input has a
        // font-size below 16px, and Ace's hidden textarea defaults smaller than
        // that, so tapping the editor would zoom the whole page. Bump the input
        // font, enable momentum scrolling, and flag the widget for CSS.
        if (isAppleTouchDevice()) {
            widget.className += ' django-ace-ios';
            var aceInput = div.querySelector('textarea.ace_text-input');
            if (aceInput) {
                aceInput.style.fontSize = '16px';
                aceInput.setAttribute('autocorrect', 'off');
                aceInput.setAttribute('autocapitalize', 'off');
                aceInput.setAttribute('spellcheck', 'false');
            }
            editor.renderer.setScrollMargin(0, 0);
            editor.setOption('dragEnabled', false);
        }

        window[widget.id] = editor;
        $(widget).trigger('ace_load', [editor]);
    }

    function enhance(widget) {
        widget.classList.remove('loading');
        apply_widget(widget);
    }

    function init() {
        var widgets = document.getElementsByClassName('django-ace-widget');

        for (var i = 0; i < widgets.length; i++) {
            var widget = widgets[i];
            if (typeof ace === 'undefined') {
                prev(widget).hidden = true;
                continue;
            }
            // Leave a field that is being edited alone, including during IME composition.
            var field = next(widget);
            if (field === document.activeElement) {
                field.addEventListener('blur', enhance.bind(null, widget), {once: true});
            } else {
                enhance(widget);
            }
        }
    }

    if (window.addEventListener) { // W3C
        window.addEventListener('load', init);
    } else if (window.attachEvent) { // Microsoft
        window.attachEvent('onload', init);
    }
})();
