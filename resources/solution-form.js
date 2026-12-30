// The browser does not reliably reveal a textarea selection made from a toolbar.
// Measure the actual wrapped line, then discard the mirror so it cannot affect Find.
function revealSourceOffset(field, start, end, marker, layout) {
    var doc = field.ownerDocument;
    var css = doc.defaultView.getComputedStyle(field);
    var lineHeight = parseFloat(css.lineHeight) || parseFloat(css.fontSize) * 1.5;
    var text = field.value;
    var first = start && text.lastIndexOf('\n', start - 1) + 1;
    var top = parseFloat(css.paddingTop);
    var left = parseFloat(css.paddingLeft);
    var measure = doc.createElement('div');
    measure.style.cssText = 'position:fixed;left:0;top:0;visibility:hidden;pointer-events:none;box-sizing:content-box';
    measure.style.width = (field.clientWidth - left - parseFloat(css.paddingRight)) + 'px';
    ['font', 'lineHeight', 'letterSpacing', 'wordSpacing', 'tabSize', 'whiteSpace', 'overflowWrap', 'wordBreak']
        .forEach(function (name) { measure.style[name] = css[name]; });
    // Cache only line offsets, never a second DOM tree of the draft. Measure
    // the interval from the nearest known line to this match, in either direction.
    var anchor = 0;
    var style = measure.style.cssText;
    if (field.wrap === 'off') {
        for (var i = text.indexOf('\n'); i >= 0 && i < first; i = text.indexOf('\n', i + 1)) top += lineHeight;
    } else {
        if (first > text.length / 2 && field.scrollHeight > field.clientHeight) {
            anchor = text.length + 1;
            top = field.scrollHeight - parseFloat(css.paddingBottom);
        }
        if (layout) {
            if (layout.text !== text || layout.style !== style) {
                Object.assign(layout, {text: text, style: style, lines: new Map()});
            }
            layout.lines.forEach(function (offset, position) {
                if (Math.abs(position - first) < Math.abs(anchor - first)) {
                    anchor = position;
                    top = offset;
                }
            });
        }
        if (anchor < first) measure.append(text.slice(anchor, first));
    }
    var stop = text.indexOf('\n', start);
    if (stop < 0) stop = text.length;
    var line = doc.createElement('div');
    line.style.position = 'relative';
    var match = doc.createElement('span');
    var until = Math.min(end, stop);
    match.textContent = text.slice(start, until) || '\u200b';
    line.append(text.slice(first, start), match, text.slice(until, stop));
    measure.append(line);
    if (anchor > first && stop < text.length) {
        var trailingLine = anchor > text.length && text.endsWith('\n');
        measure.append(text.slice(stop + 1, anchor) + (trailingLine ? '\u200b' : ''));
    }
    // Keep layout of the measurement separate from the textarea. Inserting
    // siblings forces Chromium to lay out the entire source on each keystroke.
    // The fallback contest window hides every other direct child of body.
    (field.closest('#contest-widget') || doc.body).appendChild(measure);
    top += anchor > first ? -measure.offsetHeight : line.offsetTop;
    if (layout && field.wrap !== 'off') {
        if (layout.lines.size >= 64) layout.lines.delete(layout.lines.keys().next().value);
        layout.lines.set(first, top);
    }
    var width = match.getClientRects()[0]?.width || 0;
    top += match.offsetTop;
    left += match.offsetLeft;
    measure.remove();
    var height = field.clientHeight;
    if (top < field.scrollTop || top + lineHeight > field.scrollTop + height) {
        field.scrollTop = top - (height - lineHeight) / 2;
    }
    if (left < field.scrollLeft || left + Math.max(lineHeight, width) > field.scrollLeft + field.clientWidth) {
        field.scrollLeft = left - Math.max(0, (field.clientWidth - width) / 2);
    }
    if (marker) {
        marker.style.width = Math.max(2, width) + 'px';
        marker.style.height = lineHeight + 'px';
    }
    return {top: top, left: left, height: lineHeight, width: Math.max(2, width)};
}

// On short screens the editor can scroll correctly while the page still hides the result.
// Keep the focused tool visible, and use the editor's own scroll range for the last lines.
function revealSourceLine(field, top, height, scroll) {
    var doc = field.ownerDocument;
    var win = doc.defaultView;
    var dialog = field.closest('dialog');
    var fullscreen = field.closest('.django-ace-editor-fullscreen');
    var header = fullscreen ? null : field.closest('.quick-submit-content')?.querySelector('header') ||
        doc.getElementById('contest-info') || doc.getElementById('navigation');
    var viewport = win.visualViewport;
    var fixed = header && ['sticky', 'fixed'].includes(win.getComputedStyle(header).position);
    var upper = Math.max(viewport?.offsetTop || 0, fixed ? header.getBoundingClientRect().bottom : 0);
    var lower = (viewport?.offsetTop || 0) + (viewport?.height || win.innerHeight);
    if (dialog) {
        var bounds = dialog.getBoundingClientRect();
        upper = Math.max(upper, bounds.top);
        lower = Math.min(lower, bounds.bottom);
    }
    var active = doc.activeElement;
    var tool = active?.closest('.source-tools') && active.getBoundingClientRect();
    var bottom = field.getBoundingClientRect().top + top + height;
    if (!fullscreen) {
        var distance = Math.max(0, bottom + 8 - lower);
        if (tool) {
            distance = Math.min(distance, tool.top - upper - 8);
            // After rotation the sticky contest clock can cover half the
            // language selector. Keep the row intact if the match still fits.
            var language = active.form?.elements.language?.getBoundingClientRect();
            if (language && language.top - distance < upper && language.bottom - distance > upper &&
                    bottom - language.top + 16 <= lower - upper) distance = language.top - upper - 8;
        } else if (bottom - height < upper) distance = bottom - height - upper - 8;
        if (distance) (dialog || win).scrollBy({top: distance, behavior: 'instant'});
    }
    var remaining = field.getBoundingClientRect().top + top + height - lower;
    if (remaining > 0) scroll(remaining + 8);
}

function revealAceLocation(editor, point, end) {
    var session = editor.session;
    var renderer = editor.renderer;
    // Prefer the start when a selection is too long to show both ends.
    if (end) renderer.scrollSelectionIntoView(end, point, 0.5);
    else renderer.scrollCursorIntoView(point, 0.5);
    var height = renderer.lineHeight;
    // Ace clamps the scroll offset in its next paint. Account for that limit
    // before measuring where the last line falls in the page viewport.
    var maxTop = Math.max(0, session.getScreenLength() * height - renderer.scroller.clientHeight);
    var top = session.documentToScreenPosition(point).row * height - Math.min(maxTop, session.getScrollTop());
    revealSourceLine(editor.container, top, height, function (distance) {
        session.setScrollTop(Math.min(maxTop, session.getScrollTop() + distance));
    });
}

// Both Ace and plain textareas use this toolbar. Keep the selections local
// to the form, including when it moves into a picture-in-picture window.
function setupSourceTools(form, download) {
    var source = form.elements.source;
    var controls = form.querySelector('.source-tools');
    var actions = controls.querySelector('.source-actions');
    var position = controls.querySelector('.source-position');
    var indicator = controls.querySelector('[data-line]');
    var shortPosition = controls.querySelector('[data-short-position]');
    var find = controls.querySelector('[data-find]');
    var search;
    var settings = controls.querySelector('[aria-controls$="display-panel"]');
    var line = controls.querySelector('[id$="source-line"]');
    var lineError = controls.querySelector('[id$="source-line-error"]');
    var font = controls.querySelector('[data-font]');
    var tab = controls.querySelector('[data-tab]');
    var wrap = controls.querySelector('[data-wrap]');
    var key = 'sqrtoj:editor:display';
    var editor = null;

    function applyPreferences() {
        if (editor) {
            editor.setFontSize(Number(font.value));
            editor.session.setTabSize(Number(tab.value));
            editor.session.setUseWrapMode(wrap.checked);
        } else {
            source.style.fontSize = font.value + 'px';
            source.style.tabSize = tab.value;
            source.wrap = wrap.checked ? 'soft' : 'off';
        }
    }

    function loadPreferences() {
        try {
            var saved = JSON.parse(localStorage.getItem(key)) || {};
            if (Array.from(font.options).some(function (opt) { return opt.value === saved.font; })) font.value = saved.font;
            if (Array.from(tab.options).some(function (opt) { return opt.value === saved.tab; })) tab.value = saved.tab;
            if (typeof saved.wrap === 'boolean') wrap.checked = saved.wrap;
        } catch (error) {
            // A shared device may disallow storage, or have old preferences.
        }
        applyPreferences();
    }

    function savePreferences() {
        applyPreferences();
        var warning = controls.querySelector('.source-preference-error');
        try {
            localStorage.setItem(key, JSON.stringify({font: font.value, tab: tab.value, wrap: wrap.checked}));
            warning.hidden = true;
        } catch (error) {
            warning.hidden = false;
        }
    }

    function cursor() {
        if (editor) return editor.getCursorPosition();
        var end = source.selectionDirection === 'backward' ? source.selectionStart : source.selectionEnd;
        var before = source.value.slice(0, end);
        var row = 0;
        for (var i = before.indexOf('\n'); i !== -1; i = before.indexOf('\n', i + 1)) row++;
        return {row: row, column: before.length - before.lastIndexOf('\n') - 1};
    }

    function updatePosition() {
        var current = cursor();
        indicator.textContent = indicator.dataset.format.replace('%(row)s', current.row + 1)
            .replace('%(column)s', current.column + 1);
        if (shortPosition) shortPosition.textContent = (current.row + 1) + ':' + (current.column + 1);
    }

    function focusSource() {
        // Ace's editor.focus() also retries on a timer, stealing focus after a quick Escape.
        if (editor) editor.textInput.focus();
        else source.focus();
    }

    function clearLineError() {
        line.removeAttribute('aria-invalid');
        lineError.textContent = '';
    }

    function showPanel(button, replace) {
        clearLineError();
        if (button !== find) search?.close();
        [position, settings, find].forEach(function (trigger) {
            if (!trigger) return;
            var panel = controls.querySelector('#' + CSS.escape(trigger.getAttribute('aria-controls')));
            panel.hidden = trigger !== button;
            trigger.setAttribute('aria-expanded', String(!panel.hidden));
        });
        if (button && button === find) search.open(replace);
        if (button === position) {
            line.value = cursor().row + 1;
            line.focus();
            line.select();
        }
        if (editor) editor.resize();
    }

    function invalidLocation(message, last) {
        lineError.textContent = message.replace('%(last)s', last);
        line.setAttribute('aria-invalid', 'true');
        line.focus();
    }

    function jump() {
        var parts = /^(\d+)(?::(\d+))?$/.exec(line.value.trim());
        var number = parts && Number(parts[1]);
        var lines = editor ? null : source.value.split('\n');
        var last = editor ? editor.session.getLength() : lines.length;
        if (!number || number > last) return invalidLocation(lineError.dataset.error, last);
        var content = editor ? editor.session.getLine(number - 1) : lines[number - 1];
        var column = Number(parts[2] || 1) - 1;
        if (column < 0 || column > content.length) return invalidLocation(lineError.dataset.column, content.length + 1);
        if (/[\uDC00-\uDFFF]/.test(content.charAt(column))) --column;
        showPanel(null);
        focusSource();
        if (editor) {
            editor.gotoLine(number, column, false);
            revealAceLocation(editor, editor.getCursorPosition());
        } else {
            var offset = column;
            for (var i = 0; i < number - 1; ++i) offset += lines[i].length + 1;
            source.setSelectionRange(offset, offset);
            var point = revealSourceOffset(source, offset, offset);
            revealSourceLine(source, point.top - source.scrollTop, point.height, function (distance) {
                source.scrollTop += distance;
            });
        }
        updatePosition();
    }

    function indent(outdent) {
        if (source.disabled) return;
        var text = source.value;
        var start = source.selectionStart;
        var end = source.selectionEnd;
        var direction = source.selectionDirection;
        var first = text.slice(0, start).lastIndexOf('\n') + 1;
        var stop = end > start && text[end - 1] === '\n' ? end - 1 : end;
        var last = text.indexOf('\n', stop);
        if (last < 0) last = text.length;
        var spaces = ' '.repeat(Number(tab.value));
        var remove = new RegExp('^(?:\\t| {1,' + tab.value + '})');
        var firstDelta = 0;
        var replacement = text.slice(first, last).split('\n').map(function (value, index) {
            var next = outdent ? value.replace(remove, '') : spaces + value;
            if (!index) firstDelta = next.length - value.length;
            return next;
        }).join('\n');
        var delta = replacement.length - (last - first);
        if (delta) {
            source.setRangeText(replacement, first, last, 'preserve');
            source.setSelectionRange(Math.max(first, start + firstDelta), Math.max(first, end + delta), direction);
            source.dispatchEvent(new Event('input', {bubbles: true}));
        }
        source.focus();
    }

    function attachEditor(instance) {
        editor = instance;
        var toolbar = form.querySelector('.django-ace-toolbar');
        var active = form.ownerDocument.activeElement;
        controls.querySelectorAll('[data-indent]').forEach(function (button) { button.remove(); });
        actions.appendChild(toolbar.querySelector('.django-ace-max_min'));
        toolbar.appendChild(controls);
        // Moving the toolbar can blur a search field in use while Ace was loading.
        if (controls.contains(active)) active.focus({preventScroll: true});
        editor.selection.on('changeCursor', updatePosition);
        editor.session.on('change', function () { search?.sourceChanged(); });
        search?.attach(editor);
        editor.commands.addCommand({
            name: 'gotoLine', bindKey: {win: 'Ctrl-G', mac: 'Command-G'},
            exec: function () { showPanel(position); }
        });
        applyPreferences();
        updatePosition();
    }

    function enableSearch() {
        if (!find || typeof setupSourceSearch !== 'function') return;
        search = setupSourceSearch(form, showPanel, focusSource, updatePosition);
        if (editor) search.attach(editor);
        find.hidden = false;
        find.addEventListener('click', function () {
            if (find.getAttribute('aria-expanded') === 'true') {
                showPanel(null);
                focusSource();
            } else showPanel(find);
        });
    }

    // A slow Ace download delays DOMContentLoaded. Find can already work in the plain field.
    if (typeof setupSourceSearch === 'function') enableSearch();
    else document.getElementById('source-search-script')?.addEventListener('load', enableSearch, {once: true});
    actions.hidden = position.hidden = false;
    controls.querySelector('[data-download]').addEventListener('click', download);
    [font, tab, wrap].forEach(function (field) { field.addEventListener('change', savePreferences); });
    [position, settings].forEach(function (button) {
        button.addEventListener('click', function () {
            showPanel(button.getAttribute('aria-expanded') === 'true' ? null : button);
        });
    });
    controls.addEventListener('keydown', function (event) {
        if (!event.isComposing && event.keyCode !== 229 && event.key === 'Escape' && controls.querySelector('[aria-expanded=true]')) {
            event.preventDefault();
            event.stopPropagation();
            showPanel(null);
            focusSource();
        }
    });
    line.addEventListener('input', clearLineError);
    line.addEventListener('keydown', function (event) {
        if (event.isComposing || event.keyCode === 229 || event.key !== 'Enter') return;
        event.preventDefault();
        jump();
    });
    line.closest('.source-panel').querySelector('button').addEventListener('click', jump);
    controls.querySelectorAll('[data-indent]').forEach(function (button) {
        button.addEventListener('click', function () { indent(button.dataset.indent === 'out'); });
    });
    source.addEventListener('input', function () { search?.sourceChanged(); });
    source.addEventListener('keydown', function (event) {
        if (event.isComposing || event.keyCode === 229) return;
        if (event.key === 'Escape' && controls.querySelector('[aria-expanded=true]')) {
            event.preventDefault();
            event.stopPropagation();
            showPanel(null);
            return;
        }
        if (!(event.ctrlKey || event.metaKey)) return;
        if (event.key === 'Enter') {
            event.preventDefault();
            form.requestSubmit();
        } else if (!event.altKey && !event.shiftKey && event.key.toLowerCase() === 'g') {
            event.preventDefault();
            showPanel(position);
        } else if (event.key === '[' || event.key === ']') {
            event.preventDefault();
            indent(event.key === '[');
        }
    });
    ['input', 'keyup', 'click', 'select', 'focus'].forEach(function (type) {
        source.addEventListener(type, updatePosition);
    });
    loadPreferences();
    updatePosition();
    if (form.hasAttribute('data-resubmission')) {
        // Ace attaches on load. A restored page or an early edit already has a caret.
        window.addEventListener('pageshow', function (event) {
            if (!location.hash.startsWith('#line-') || event.persisted || source.disabled || source.readOnly ||
                    source.value !== source.defaultValue ||
                    document.activeElement !== document.body) return;
            showPanel(position);
            line.value = location.hash.slice(6);
            jump();
        }, {once: true});
    }
    return {attach: attachEditor, refresh: updatePosition, focus: focusSource, close: function () { showPanel(null); }};
}

// The full page, contest dialog and floating window all import the same form.
// The widget prefixes IDs when moving the form to another document.
function setupSolutionForm(form, useAce) {
    var language = form.elements.language;
    if (!language) return null;

    var source = form.elements.source;
    var picker = form.querySelector('.source-picker');
    var upload = form.elements.submission_file;
    var dropZone = form.querySelector('.file-drop');
    var feedback = form.querySelector('.solution-feedback');
    var messages = form.dataset;
    var editor = null;
    var revision = 0;
    var sourceEdited = false;
    var reader = null;
    var template = '';
    var templateLanguage = null;
    var templateActions = form.querySelector('.source-templates');
    var saveTemplateButton = templateActions.querySelector('[data-save-template]');
    var removeTemplateButton = templateActions.querySelector('[data-remove-template]');
    var templateStatus = form.querySelector('.source-template-status');
    var templateError = form.querySelector('.source-template-error');
    var initial = messages.bound === 'true' ? '' : source.value;
    var previousAttributes = new Map();
    var undo = form.querySelector('.source-import');
    var previousFile = null;
    var tools = setupSourceTools(form, downloadSource);

    if (useAce) {
        // Reserve the toolbar in its final location while Ace loads. Leave it
        // outside the widget's own toolbar until enhancement succeeds.
        form.querySelector('.django-ace-toolbar').before(form.querySelector('.source-tools'));
    } else {
        form.querySelector('.django-ace-toolbar').remove();
        form.querySelector('.django-ace-widget').remove();
        source.classList.add('contest-source-editor');
    }

    function option() {
        return language.options[language.selectedIndex];
    }

    function fileOnly() {
        return option() && option().dataset.fileonly === 'True';
    }

    function isDirty() {
        return Boolean(reader || upload.files.length ||
            (source.value && source.value !== initial && source.value !== template));
    }

    function clearError() {
        feedback.hidden = true;
        previousAttributes.forEach(function (values, field) {
            Object.keys(values).forEach(function (attr) {
                if (values[attr] === null) field.removeAttribute(attr);
                else field.setAttribute(attr, values[attr]);
            });
        });
        previousAttributes.clear();
    }

    function showError(message, field) {
        clearError();
        feedback.textContent = message;
        feedback.hidden = false;
        if (!field) {
            feedback.focus();
            return false;
        }
        previousAttributes.set(field, {
            'aria-invalid': field.getAttribute('aria-invalid'),
            'aria-describedby': field.getAttribute('aria-describedby')
        });
        field.setAttribute('aria-invalid', 'true');
        field.setAttribute('aria-describedby', feedback.id);
        field.focus();
        return false;
    }

    function setSource(text) {
        tools.close();
        if (editor) editor.session.setValue(text);
        else {
            source.value = text;
            source.setSelectionRange(0, 0);
        }
        tools.refresh();
    }

    function downloadSource() {
        if (!source.value) return showError(messages.empty, editor ? editor.textInput.getElement() : source);
        var link = form.ownerDocument.createElement('a');
        var blob = new Blob([source.value], {type: 'text/plain;charset=utf-8'});
        var url = URL.createObjectURL(blob);
        link.href = url;
        link.download = messages.problem + '.' + (option().dataset.ext || 'txt');
        link.click();
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    }

    function savedTemplate() {
        try { return localStorage.getItem(messages.templateKey + language.value); }
        catch (error) { return null; }
    }

    function changeTemplate(remove) {
        if (reader || fileOnly()) return;
        if (!remove && !source.value.trim()) return showError(messages.empty, editor.textInput.getElement());
        if (!remove && source.value.length > 1048576) return showError(messages.tooLong, editor.textInput.getElement());
        if (!window.confirm(remove ? messages.removeTemplate : messages.store)) return;
        var key = messages.templateKey + language.value;
        try {
            if (remove) localStorage.removeItem(key);
            else localStorage.setItem(key, source.value);
        } catch (error) {
            templateStatus.textContent = remove ? messages.removeError : messages.saveError;
            return;
        }
        if (remove && document.activeElement === removeTemplateButton) saveTemplateButton.focus();
        removeTemplateButton.hidden = remove;
        templateError.hidden = true;
        templateStatus.textContent = remove ? messages.removed : messages.saved;
        editor.resize();
    }

    function loadTemplate() {
        if (!editor || fileOnly() || reader || (source.value && source.value !== template)) return;
        // Returning from a file-only language leaves the original buffer intact.
        if (source.value && language.value === templateLanguage) return;
        if (source.value) setSource('');
        template = '';
        var current = ++revision;
        function relevant() {
            return revision === current && form.isConnected;
        }
        function apply(text) {
            if (!relevant()) return;
            setSource(text);
            template = source.value;
            templateLanguage = language.value;
        }
        function failed() {
            if (!relevant()) return;
            templateError.hidden = false;
            editor.resize();
        }
        var local = savedTemplate();
        if (local !== null) return apply(local);
        $.ajax({
            url: messages.templateUrl, data: {id: language.value}, dataType: 'text', timeout: 10000
        }).done(function (text, status, xhr) {
            var type = xhr.getResponseHeader('Content-Type') || '';
            if (typeof text !== 'string' || !/^text\/plain(?:;|$)/i.test(type) ||
                    text.length > 1048576 || text.includes('\0')) return failed();
            apply(text);
        }).fail(failed);
    }

    function cancelRead() {
        if (!reader) return;
        var pending = reader;
        reader = null;
        pending.abort();
        picker.value = '';
    }

    function configureEditor(preserveSource) {
        if (!editor || !option() || fileOnly()) return;
        removeTemplateButton.hidden = savedTemplate() === null;
        editor.resize();
        editor.session.setMode('ace/mode/' + option().dataset.ace);
        if (!preserveSource) loadTemplate();
    }

    function showRuntime(selected) {
        var details = form.querySelector('.runtime-details');
        details.hidden = !selected;
        if (!selected) return;
        var values = selected.dataset;
        details.querySelector('.runtime-version').textContent = values.info;
        details.querySelector('[data-time]').textContent = values.time;
        var memory = details.querySelector('[data-memory]');
        memory.textContent = values.memory;
        memory.title = values.kib;
    }

    function syncMode(preserveSource) {
        cancelRead();
        ++revision;
        templateStatus.textContent = '';
        templateError.hidden = true;
        clearError();
        var file = fileOnly();
        tools.close();
        var selected = option();
        source.disabled = file;
        picker.disabled = file;
        form.querySelector('.file-label').hidden = file;
        form.querySelector('.editor-help').hidden = file || !editor;
        upload.disabled = !file;
        form.querySelector('.source-entry').hidden = file;
        undo.hidden = file || !previousFile;
        form.querySelector('.file-entry').hidden = !file;
        showRuntime(selected);
        if (!selected) return;
        if (file) {
            upload.accept = '.' + selected.dataset.ext;
            dropZone.textContent = messages.fileHelp.replace('%(ext)s', upload.accept)
                .replace('%(limit)s', selected.dataset.fileSize);
        } else configureEditor(preserveSource);
    }

    function readSource() {
        var file = picker.files[0];
        if (picker.files.length > 1) {
            picker.value = '';
            return showError(messages.oneFile, picker);
        }
        if (reader) {
            var pending = reader;
            reader = null;
            pending.abort();
        }
        if (!file) return;
        picker.value = '';
        if (file.size > 4 * 1048576) return showError(messages.tooLong, picker);
        if (source.value && source.value !== template && !form.ownerDocument.defaultView.confirm(messages.replace)) return;
        clearError();
        var current = ++revision;
        var incoming = reader = new FileReader();
        incoming.onloadend = function () {
            if (reader !== incoming) return;
            reader = null;
            if (current !== revision || !form.isConnected) return;
            if (incoming.error) return showError(messages.readError, picker);
            if (incoming.result.length > 1048576) return showError(messages.tooLong, picker);
            if (incoming.result.includes('\0')) return showError(messages.readError, picker);
            var extension = file.name.split('.').pop().toLowerCase();
            var languages = Array.from(language.options);
            var match = languages.reverse().find(function (opt) {
                return opt.dataset.fileonly === 'False' && opt.dataset.ext.toLowerCase() === extension;
            });
            previousFile = {value: source.value, language: language.value};
            setSource(incoming.result);
            if (match && option().dataset.ext.toLowerCase() !== extension) language.value = match.value;
            syncMode(true);
            previousFile.revision = revision;
            undo.querySelector('span').textContent = messages.imported.replace('%(filename)s', function () {
                return file.name;
            });
        };
        reader.readAsText(file);
    }

    function attachEditor(instance) {
        editor = instance;
        templateActions.hidden = false;
        saveTemplateButton.addEventListener('click', function () { changeTemplate(false); });
        removeTemplateButton.addEventListener('click', function () { changeTemplate(true); });
        templateError.querySelector('button').addEventListener('click', function () {
            templateError.hidden = true;
            tools.focus();
            loadTemplate();
        });
        var input = editor.textInput.getElement();
        var hint = form.querySelector('.editor-help');
        var toolbar = form.querySelector('.django-ace-toolbar');
        tools.attach(editor);
        input.addEventListener('keydown', function (event) {
            // Shift+Escape uses the widget's normal return to the toolbar.
            if (event.key !== 'Escape' || event.shiftKey || event.isComposing || event.keyCode === 229 ||
                    event.defaultPrevented || toolbar.closest('.django-ace-editor-fullscreen')) return;
            var next = form.querySelector('.submit-bar :is(select, button):enabled');
            if (!next) return;
            event.preventDefault();
            event.stopPropagation();
            next.focus();
        });
        if (source.hasAttribute('aria-invalid')) input.setAttribute('aria-invalid', 'true');
        input.setAttribute('aria-describedby', hint.id + (source.getAttribute('aria-describedby') ? ' ' + source.getAttribute('aria-describedby') : ''));
        if (previousAttributes.has(source)) {
            var previous = previousAttributes.get(source);
            previousAttributes.set(input, {
                'aria-invalid': previous['aria-invalid'],
                'aria-describedby': [hint.id, previous['aria-describedby']].filter(Boolean).join(' ')
            });
        }
        editor.session.on('change', function () {
            ++revision;
            if (!templateError.hidden || templateStatus.textContent) {
                templateError.hidden = true;
                templateStatus.textContent = '';
                editor.resize();
            }
            clearError();
        });
        editor.setShowPrintMargin(false);
        editor.commands.addCommand({
            name: 'submit', bindKey: {win: 'Ctrl-Enter', mac: 'Command-Enter'},
            exec: function () { form.requestSubmit(); }
        });
        editor.commands.addCommand({
            name: 'open', bindKey: {win: 'Ctrl-O', mac: 'Command-O'},
            exec: function () { picker.click(); }
        });
        editor.commands.addCommand({
            name: 'save', bindKey: {win: 'Ctrl-S', mac: 'Command-S'},
            exec: function () { changeTemplate(false); }
        });
        // Enhancing the same field is not a language change. Keep imports, validation and undo history intact.
        hint.hidden = fileOnly();
        configureEditor(sourceEdited || previousFile !== null || !feedback.hidden || messages.bound === 'true');
    }

    function validate() {
        clearError();
        if (!navigator.onLine) return showError(messages.offline);
        if (reader) return showError(messages.reading);
        if (fileOnly()) {
            var file = upload.files[0];
            if (upload.files.length > 1) return showError(messages.oneFile, upload);
            if (!file) return showError(messages.choose, upload);
            if (!file.name.toLowerCase().endsWith(upload.accept.toLowerCase()) ||
                    file.size > Number(option().dataset.fileSize) * 1024 * 1024) {
                return showError(dropZone.textContent, upload);
            }
        } else {
            var field = editor ? editor.textInput.getElement() : source;
            if (!source.value.trim()) return showError(messages.empty, field);
            if (source.value.length > 1048576) return showError(messages.tooLong, field);
        }
        return true;
    }

    function allowDrop(zone, field) {
        zone.addEventListener('dragover', function (event) {
            if (Array.from(event.dataTransfer.types).includes('Files')) event.preventDefault();
        });
        zone.addEventListener('drop', function (event) {
            if (!event.dataTransfer.files.length) return;
            event.preventDefault();
            event.stopPropagation();
            if (event.dataTransfer.files.length !== 1) {
                cancelRead();
                return showError(messages.oneFile, field);
            }
            field.files = event.dataTransfer.files;
            field.dispatchEvent(new Event('change'));
        }, true);
    }

    undo.querySelector('button').addEventListener('click', function () {
        if (!previousFile || source.disabled) return;
        if (revision !== previousFile.revision && !form.ownerDocument.defaultView.confirm(messages.restore)) return;
        cancelRead();
        language.value = previousFile.language;
        setSource(previousFile.value);
        previousFile = null;
        syncMode(true);
        tools.focus();
    });

    allowDrop(dropZone, upload);
    allowDrop(form.querySelector('.source-entry'), picker);
    language.addEventListener('change', function () { syncMode(false); });
    picker.addEventListener('change', readSource);
    upload.addEventListener('change', clearError);
    source.addEventListener('input', function () {
        sourceEdited = true;
        ++revision;
        clearError();
    });
    syncMode();
    return {
        attachEditor: attachEditor, validate: validate, isDirty: isDirty, showError: showError,
        focusSolution: function () {
            // A folded or narrow statement sits above the form. Reveal the surrounding lines as well as the caret.
            form.scrollIntoView({block: 'nearest', inline: 'nearest', behavior: 'instant'});
            if (fileOnly()) {
                upload.focus();
                return;
            }
            tools.focus();
            if (editor) revealAceLocation(editor, editor.getCursorPosition());
        },
        resize: function () { if (editor) editor.resize(); }
    };
}

function setupStatementSplit(statement, resize) {
    var workspace = statement.parentElement;
    var handle = workspace.querySelector('.statement-splitter');
    var layout = window.matchMedia(statement.dataset.openWhen);
    var minimum = Number(handle.getAttribute('aria-valuemin'));
    var maximum = Number(handle.getAttribute('aria-valuemax'));
    var defaultWidth = Number(handle.getAttribute('aria-valuenow'));
    var width = defaultWidth;
    var drag;
    var storageKey = 'sqrtoj:editor:statement-width';

    function setWidth(value) {
        value = Math.max(minimum, Math.min(maximum, Math.round(value)));
        if (width === value) return;
        width = value;
        workspace.style.setProperty('--left-pane', width + 'fr');
        workspace.style.setProperty('--right-pane', (100 - width) + 'fr');
        handle.setAttribute('aria-valuenow', width);
        handle.setAttribute('aria-valuetext', width + '%');
        resize();
    }

    function save() {
        try {
            localStorage.setItem(storageKey, String(width));
        } catch (error) { /* Keep the selected split for this page. */ }
    }

    function cancel() {
        if (!drag) return;
        var previous = drag;
        drag = null;
        if (handle.hasPointerCapture(previous.id)) handle.releasePointerCapture(previous.id);
        setWidth(previous.width);
    }

    handle.addEventListener('pointerdown', function (event) {
        if (drag || event.button !== 0 || !event.isPrimary) return;
        handle.setPointerCapture(event.pointerId);
        handle.focus({preventScroll: true});
        drag = {id: event.pointerId, x: event.clientX, width: width, space: workspace.clientWidth - handle.offsetWidth};
    });
    handle.addEventListener('pointermove', function (event) {
        if (drag && event.pointerId === drag.id) setWidth(drag.width + 100 * (event.clientX - drag.x) / drag.space);
    });
    handle.addEventListener('pointerup', function (event) {
        if (!drag || event.pointerId !== drag.id) return;
        drag = null;
        save();
    });
    handle.addEventListener('lostpointercapture', cancel);
    handle.addEventListener('dblclick', function () {
        setWidth(defaultWidth);
        save();
    });
    handle.addEventListener('keydown', function (event) {
        if (event.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
        if (event.key === 'Escape') return cancel();
        if (drag) return;
        var step = event.shiftKey ? 1 : 5;
        var values = {ArrowLeft: width - step, ArrowRight: width + step, Home: minimum, End: maximum, Enter: defaultWidth};
        if (!Object.hasOwn(values, event.key)) return;
        event.preventDefault();
        setWidth(values[event.key]);
        save();
    });
    try {
        var saved = Number(localStorage.getItem(storageKey));
        if (saved >= minimum && saved <= maximum) setWidth(saved);
    } catch (error) { /* The default split works with storage disabled. */ }
    handle.setAttribute('aria-valuetext', width + '%');
    handle.hidden = false;
    layout.addEventListener('change', function () {
        cancel();
        if (!layout.matches && document.activeElement === handle) statement.querySelector('summary').focus();
        resize();
    });
}

function setupSolutionPage(form) {
    var solution = setupSolutionForm(form, true);
    var submit = form.querySelector('button[type=submit]');
    var label = submit.querySelector('span');
    var originalLabel = label.textContent;
    var statement = document.querySelector('.solution-statement');
    setupStatementSplit(statement, solution.resize);
    statement.querySelectorAll('[data-return-solution]').forEach(function (link) {
        link.addEventListener('click', function (event) {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            solution.focusSolution();
        });
    });
    function fitStatement() {
        if (statement.open) window.sqrtojTypeset?.(statement, statement.dataset);
        solution.resize();
    }
    statement.addEventListener('toggle', fitStatement);
    document.addEventListener('DOMContentLoaded', fitStatement);
    $('#ace_source').on('ace_load', function (event, editor) {
        solution.attachEditor(editor);
    });
    form.addEventListener('submit', function (event) {
        if (submit.disabled || !solution.validate()) {
            event.preventDefault();
            return;
        }
        submit.disabled = true;
        label.textContent = form.dataset.sending;
        form.setAttribute('aria-busy', 'true');
    });
    window.addEventListener('beforeunload', function (event) {
        if (form.hasAttribute('aria-busy') || !solution.isDirty()) return;
        event.preventDefault();
        event.returnValue = '';
    });
    window.addEventListener('pageshow', function (event) {
        if (!event.persisted || !form.hasAttribute('aria-busy')) return;
        form.removeAttribute('aria-busy');
        submit.disabled = false;
        label.textContent = originalLabel;
    });
}

// Include the body in the deadline. A stalled download can also lock the dialog.
async function fetchSolutionPage(url, options, timeout) {
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, timeout || 15000);
    try {
        var response = await fetch(url, Object.assign({
            credentials: 'same-origin', cache: 'no-store', signal: controller.signal
        }, options));
        var html = response.redirected || response.status >= 500 ? '' : await response.text();
        return {response: response, html: html};
    } finally {
        clearTimeout(timer);
    }
}

function mountSolutionForm(container, url, loading, onReady, onSuccess) {
    async function load(retrying) {
        container.replaceChildren(loading.content.cloneNode(true));
        var status = container.querySelector('[role=status]');
        if (retrying) {
            status.tabIndex = -1;
            status.focus();
        }
        try {
            var solution = await loadSolutionForm(container, url, onSuccess);
            if (container.isConnected) onReady(solution);
        } catch (error) {
            if (!container.isConnected) return;
            var retry = container.ownerDocument.createElement('button');
            retry.type = 'button';
            retry.className = 'btn-secondary';
            retry.textContent = loading.dataset.retry;
            retry.addEventListener('click', function () { load(true); });
            var wasFocused = container.ownerDocument.activeElement === status;
            status.setAttribute('role', 'alert');
            status.textContent = loading.dataset.failed;
            container.replaceChildren(status, retry);
            if (wasFocused) retry.focus();
        }
    }
    load(false);
}

// Import only the form. Keep the parent page's editor, labels and CSRF field
// independent of any form rendered in the floating window.
async function loadSolutionForm(container, url, onSuccess) {
    var target = new URL(url, location.href);
    if (target.origin !== location.origin) throw new Error('Unexpected form origin');
    target.searchParams.set('overlay', '1');
    var headers = {'X-Requested-With': 'XMLHttpRequest'};
    var page = await fetchSolutionPage(target, {headers: headers});
    if (!page.response.ok || page.response.redirected) throw new Error('Form unavailable');
    var parsed = new DOMParser().parseFromString(page.html, 'text/html');
    var original = parsed.querySelector('#problem_submit');
    if (!original) throw new Error('No form');
    if (!container.isConnected) return;
    var form = container.ownerDocument.importNode(original, true);
    var prefix = container.id + '-';
    form.id = prefix + form.id;
    form.querySelectorAll('[id]').forEach(function (node) { node.id = prefix + node.id; });
    ['for', 'aria-describedby', 'aria-labelledby', 'aria-controls'].forEach(function (attr) {
        form.querySelectorAll('[' + attr + ']').forEach(function (node) {
            var refs = node.getAttribute(attr).split(/\s+/).map(function (id) { return prefix + id; });
            node.setAttribute(attr, refs.join(' '));
        });
    });
    form.action = target.href;
    form.classList.remove('card');
    var solution = setupSolutionForm(form, false);
    var restoreFocus = container.contains(container.ownerDocument.activeElement);
    container.replaceChildren(form);
    if (restoreFocus) (form.elements.language || form.querySelector('a'))?.focus();
    if (!solution) return null;

    var submit = form.querySelector('[type=submit]');
    var label = submit.querySelector('span');
    var initialLabel = label.textContent;
    var completed = false;
    var sending = false;
    form.addEventListener('submit', async function (event) {
        event.preventDefault();
        if (sending || completed || submit.disabled || !solution.validate()) return;
        var body = new FormData(form);
        sending = true;
        form.setAttribute('aria-busy', 'true');
        submit.disabled = true;
        label.textContent = form.dataset.sending;
        var fields = Array.from(form.querySelectorAll('input:enabled,textarea:enabled,select:enabled,button:enabled'));
        fields.forEach(function (field) { field.disabled = true; });
        var failure = form.dataset.unknown;
        var result;
        try {
            // A lost response does not tell us whether the write reached the judge.
            // Only an explicit user action may send the form again.
            var sent = await fetchSolutionPage(target, {
                method: 'POST', headers: headers, body: body
            }, form.elements.submission_file.files.length ? 120000 : 30000);
            var reply = sent.response;
            var locationUrl = new URL(reply.url);
            if (reply.ok && reply.redirected && locationUrl.origin === location.origin) {
                result = locationUrl.pathname.match(/\/submission\/(\d+)\/?$/);
            }
            if (!result && !reply.redirected && reply.status < 500) {
                var rejected = new DOMParser().parseFromString(sent.html, 'text/html');
                var reason = rejected.querySelector('#problem_submit .errorlist, .message-body');
                if (reason) failure = reason.textContent.trim();
                else if (reply.status >= 400 || rejected.querySelector('#problem_submit')) failure = form.dataset.rejected;
            }
        } catch (error) {
            // The draft stays editable, including after a network failure.
        }
        sending = false;
        form.removeAttribute('aria-busy');
        completed = Boolean(result);
        if (completed) {
            if (window.trackSubmission) window.trackSubmission(result[1], true);
            onSuccess(reply.url, result[1]);
            return;
        }
        fields.forEach(function (field) { field.disabled = false; });
        submit.disabled = false;
        label.textContent = initialLabel;
        solution.showError(failure);
    });
    return {
        dirty: function () { return !completed && solution.isDirty(); },
        canClose: function () {
            return !sending && (!this.dirty() || window.confirm(form.dataset.discard));
        }
    };
}

function copySolutionStyles(target) {
    target.documentElement.lang = document.documentElement.lang;
    target.documentElement.dataset.theme = document.documentElement.dataset.theme;
    target.documentElement.dataset.palette = document.documentElement.dataset.palette;
    if (document.documentElement.hasAttribute('data-compact')) {
        target.documentElement.dataset.compact = document.documentElement.dataset.compact;
    } else {
        delete target.documentElement.dataset.compact;
    }
    // A floating draft must remain usable even when a second request for CSS stalls.
    // Construct sheets in the receiving window, preserving their relative asset URLs.
    document.querySelectorAll('link[rel=stylesheet]').forEach(function (link) {
        if (link.disabled) return;
        try {
            var sheet = new target.defaultView.CSSStyleSheet({baseURL: link.href, media: link.media});
            sheet.replaceSync(Array.from(link.sheet.cssRules, function (rule) { return rule.cssText; }).join('\n'));
            target.adoptedStyleSheets.push(sheet);
        } catch (error) {
            // Cross-origin or still-loading sheets may not expose their rules.
            var copy = target.createElement('link');
            copy.rel = 'stylesheet';
            copy.href = link.href;
            if (link.media) copy.media = link.media;
            target.head.appendChild(copy);
        }
    });
    document.fonts.forEach(function (font) {
        if (font.status !== 'loaded') return;
        try {
            target.fonts.add(font);
        } catch (error) {
            // Some engines keep CSS-connected faces in their original document.
            // The copied stylesheets still include the font declarations.
        }
    });
}
