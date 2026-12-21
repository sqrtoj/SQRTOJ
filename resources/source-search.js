// The enhanced editor and each contest textarea have independent drafts and offsets.
function setupSourceSearch(form, showPanel, focusSource, updatePosition) {
    'use strict';
    const source = form.elements.source;
    const trigger = form.querySelector('[data-find]');
    const panel = form.querySelector('.source-find');
    const query = panel.querySelector('[data-query]');
    const count = panel.querySelector('[data-count]');
    const sensitive = panel.querySelector('[data-case]');
    const word = panel.querySelector('[data-word]');
    const pattern = panel.querySelector('[data-pattern]');
    const scope = panel.querySelector('[data-scope]');
    const selectAll = panel.querySelector('[data-select-matches]');
    const toggle = panel.querySelector('[data-toggle-replace]');
    const replacePanel = panel.querySelector('.find-replace');
    const replacement = panel.querySelector('[data-replacement]');
    const replace = panel.querySelector('[data-replace]');
    const replaceAll = panel.querySelector('[data-replace-all]');
    const undo = panel.querySelector('[data-undo-replace]');
    const changes = panel.querySelector('[data-changes]');
    const error = panel.querySelector('[role=alert]');
    const steps = panel.querySelectorAll('[data-step]');
    const limit = 10000;
    const maxLength = 1048576;
    let editor, original, snapshot, worker, timer;
    let ranges = [], groups = [], index = -1;
    let changing = false;
    let marker, point, observer;
    const layout = {};

    // A blurred textarea has no visible selection in either browser. Paint the
    // first matched segment without duplicating any source in the document.
    function moveMarker() {
        if (!point) return;
        const top = point.top - source.scrollTop;
        const left = point.left - source.scrollLeft;
        const outside = top + point.height <= 0 || top >= source.clientHeight ||
            left + point.width <= 0 || left >= source.clientWidth;
        marker.style.visibility = outside ? 'hidden' : '';
        marker.style.top = (source.offsetTop + source.clientTop + top) + 'px';
        marker.style.left = (source.offsetLeft + source.clientLeft + left) + 'px';
    }

    function clearMarker() {
        point = null;
        if (marker) marker.style.visibility = 'hidden';
    }

    function revealNative(start, end) {
        if (!marker) {
            marker = source.ownerDocument.createElement('span');
            marker.className = 'source-match';
            marker.setAttribute('aria-hidden', 'true');
        }
        point = revealSourceOffset(source, start, end, marker, layout);
        revealSourceLine(source, point.top - source.scrollTop, point.height, distance => {
            source.scrollTop += distance;
        });
        if (!marker.isConnected) source.after(marker);
        moveMarker();
    }

    function text() {
        return editor ? editor.getValue() : source.value;
    }

    function selection() {
        if (!editor) return [source.selectionStart, source.selectionEnd];
        const range = editor.getSelectionRange();
        const doc = editor.session.doc;
        return [doc.positionToIndex(range.start), doc.positionToIndex(range.end)];
    }

    function aceRange([start, end]) {
        const doc = editor.session.doc;
        return {start: doc.indexToPosition(start), end: doc.indexToPosition(end)};
    }

    function reveal([start, end]) {
        if (editor) {
            const range = aceRange([start, end]);
            editor.session.unfold(range.start);
            editor.selection.fromJSON(range);
            revealAceLocation(editor, range.start, range.end);
        } else {
            source.setSelectionRange(start, end);
            revealNative(start, end);
        }
        updatePosition();
    }

    // Reflow can move a match without changing the selection or the query.
    function watchLayout() {
        observer?.disconnect();
        if (typeof ResizeObserver === 'undefined') return;
        observer = new ResizeObserver(() => {
            if (panel.hidden || index < 0 || !form.isConnected) return;
            if (editor) editor.resize();
            if (panel.contains(form.ownerDocument.activeElement)) {
                if (editor) {
                    const range = editor.getSelectionRange();
                    revealAceLocation(editor, range.start, range.end);
                } else revealNative(...ranges[index]);
            } else if (point) clearMarker();
        });
        observer.observe(editor ? editor.container : source);
        observer.observe(panel);
    }

    function pressed(button) {
        return button.getAttribute('aria-pressed') === 'true';
    }

    function cancelPattern() {
        clearTimeout(timer);
        worker?.terminate();
        worker = null;
        panel.removeAttribute('aria-busy');
    }

    function resetResults() {
        cancelPattern();
        clearMarker();
        ranges = [];
        groups = [];
        index = -1;
        count.textContent = '';
        error.textContent = '';
        query.removeAttribute('aria-invalid');
        steps.forEach(button => { button.disabled = true; });
        replace.disabled = replaceAll.disabled = selectAll.disabled = true;
    }

    function setCurrent(next) {
        index = next;
        count.textContent = (index + 1) + ' / ' + ranges.length;
        replace.disabled = index < 0;
        steps.forEach(button => { button.disabled = ranges.length === 1 && index >= 0; });
    }

    function syncSelection() {
        if (changing || !ranges.length) return;
        const [start, end] = selection();
        if (ranges[index]?.[0] === start && ranges[index][1] === end) return;
        const current = ranges.findIndex(pair => pair[0] === start && pair[1] === end);
        if (current !== index) {
            clearMarker();
            setCurrent(current);
        }
    }

    function goTo(next) {
        if (!ranges.length) return;
        setCurrent((next + ranges.length) % ranges.length);
        reveal(ranges[index]);
    }

    function advance(direction) {
        if (index >= 0) return goTo(index + direction);
        const [start] = selection();
        const next = ranges.findIndex(pair => pair[0] >= start);
        goTo((next < 0 ? 0 : next) - (direction < 0 ? 1 : 0));
    }

    function showResults(results, offset, start) {
        cancelPattern();
        if (!form.isConnected || panel.hidden) return;
        if (results.error) {
            error.textContent = panel.dataset[results.error];
            if (results.error === 'invalid') query.setAttribute('aria-invalid', 'true');
            return;
        }
        if (!results.ranges.length) {
            count.textContent = panel.dataset.empty;
            return;
        }
        ranges = results.ranges;
        if (offset) ranges.forEach(pair => { pair[0] += offset; pair[1] += offset; });
        groups = results.groups || [];
        replaceAll.disabled = false;
        // Thousands of independent cursors are more expensive than a single batch edit.
        selectAll.disabled = ranges.length > 500;
        // The solver may have moved the caret while the pattern worker was busy.
        if (form.ownerDocument.activeElement === (editor ? editor.textInput.getElement() : source)) {
            setCurrent(-1);
            return syncSelection();
        }
        const first = ranges.findIndex(pair => pair[0] >= start);
        goTo(first < 0 ? 0 : first);
    }

    function evaluatePattern(options, finish) {
        panel.setAttribute('aria-busy', 'true');
        count.textContent = '…';
        timer = setTimeout(function () {
            const unavailable = () => finish({error: 'unavailable'});
            try {
                const active = worker = new Worker(panel.dataset.patternWorker);
                active.onmessage = event => {
                    if (active === worker) finish(event.data);
                };
                active.onerror = event => {
                    event.preventDefault();
                    if (active === worker) unavailable();
                };
                active.onmessageerror = () => {
                    if (active === worker) unavailable();
                };
                timer = setTimeout(unavailable, 1500);
                active.postMessage(options);
            } catch (failure) {
                unavailable();
            }
        }, 120);
    }

    function find(start) {
        resetResults();
        if (!query.value) return;
        if (query.value.length > 8192) {
            error.textContent = panel.dataset.tooLong;
            query.setAttribute('aria-invalid', 'true');
            return;
        }
        const offset = pressed(scope) ? original[0] : 0;
        const code = text();
        const content = pressed(scope) ? code.slice(...original) : code;
        const finish = results => {
            // A selection may start or end in the middle of an identifier.
            if (pressed(scope) && pressed(word) && results.ranges?.length) {
                const [from, to] = original;
                if (results.ranges[0][0] === 0 && /[\p{ID_Continue}$]$/u.test(code.slice(Math.max(0, from - 2), from))) {
                    results.ranges.shift();
                    results.groups?.shift();
                }
                if (results.ranges.at(-1)?.[1] === content.length && /^[\p{ID_Continue}$]/u.test(code.slice(to, to + 2))) {
                    results.ranges.pop();
                    results.groups?.pop();
                }
            }
            showResults(results, offset, start);
        };
        if (pressed(pattern)) {
            evaluatePattern({
                text: content, query: query.value, sensitive: pressed(sensitive), word: pressed(word), limit
            }, finish);
            return;
        }
        // Only escaped text reaches the main thread's regular expression.
        let needle = query.value.replace(/[.*+?^$}{()|[\]\\]/g, '\\$&');
        if (pressed(word)) needle = '(?<![\\p{ID_Continue}$])' + needle + '(?![\\p{ID_Continue}$])';
        const matcher = new RegExp(needle, pressed(sensitive) ? 'gu' : 'giu');
        const found = [];
        for (const match of content.matchAll(matcher)) {
            if (found.length >= limit) return finish({error: 'limit'});
            found.push([match.index, match.index + match[0].length]);
        }
        finish({ranges: found});
    }

    function write(start, end, value) {
        changing = true;
        try {
            if (editor) {
                editor.session.markUndoGroup();
                editor.selection.fromJSON(aceRange([start, end]));
                editor.session.replace(editor.getSelectionRange(), value);
                editor.session.markUndoGroup();
            } else {
                source.setRangeText(value, start, end, 'select');
                source.dispatchEvent(new Event('input', {bubbles: true}));
            }
        } finally {
            changing = false;
        }
    }

    function clearUndo() {
        changes.textContent = '';
        undo.hidden = true;
        snapshot = null;
    }

    function change(all) {
        if (!ranges.length || source.disabled) return;
        // Selection events can arrive after the button click. Check the actual
        // highlighted text before changing a single occurrence.
        syncSelection();
        if (index < 0 && !all) return;
        const code = text();
        const first = all ? 0 : index;
        const last = all ? ranges.length - 1 : index;
        const start = ranges[first][0];
        const end = ranges[last][1];
        const parts = [];
        let cursor = start;
        let size = code.length - (end - start);
        for (let i = first; i <= last; i++) {
            const [from, to] = ranges[i];
            const gap = code.slice(cursor, from);
            let insert = replacement.value;
            if (pressed(pattern)) {
                // Expand captures as text. Never evaluate the user's pattern on the main thread.
                let expanded = 0;
                insert = insert.replace(/\$(\$|&|[1-9]\d?)/g, (token, group) => {
                    if (expanded > maxLength) return '';
                    const value = group === '$' ? '$' : group === '&' ? code.slice(from, to) :
                        groups[i] && Number(group) <= groups[i].length ? groups[i][Number(group) - 1] || '' : token;
                    expanded += value.length;
                    return value;
                });
            }
            size += gap.length + insert.length;
            if (size > maxLength) {
                error.textContent = form.dataset.tooLong;
                return;
            }
            parts.push(gap, insert);
            cursor = to;
        }
        const value = parts.join('');
        const old = code.slice(start, end);
        if (value === old) return goTo(index + 1);
        const after = start + value.length;
        snapshot = {start, after, old, original, selection: selection(), scoped: pressed(scope)};
        write(start, end, value);
        if (pressed(scope)) original = [original[0], original[1] + after - end];
        else {
            original = [after, after];
            scope.hidden = true;
        }
        changes.textContent = panel.dataset.replaced.replace('%(count)s', last - first + 1);
        undo.hidden = false;
        replacement.focus();
        reveal([start, all ? start : after]);
        find(after + (start === end ? 1 : 0));
    }

    undo.addEventListener('click', function () {
        if (!snapshot) return;
        write(snapshot.start, snapshot.after, snapshot.old);
        original = snapshot.original;
        scope.hidden = original[0] === original[1];
        scope.setAttribute('aria-pressed', String(snapshot.scoped));
        const target = snapshot.selection;
        clearUndo();
        query.focus();
        reveal(target);
        find(target[0]);
    });

    function showReplacement(expand) {
        toggle.setAttribute('aria-expanded', String(expand));
        replacePanel.hidden = !expand;
        if (expand) replacement.focus();
        editor?.resize();
        if (index >= 0) reveal(ranges[index]);
    }

    function open(expand) {
        original = selection();
        scope.hidden = original[0] === original[1];
        scope.setAttribute('aria-pressed', 'false');
        const selected = text().slice(...original);
        if (selected && !/[\r\n]/.test(selected)) {
            query.value = selected;
            pattern.setAttribute('aria-pressed', 'false');
        }
        showReplacement(Boolean(expand));
        const field = expand && query.value ? replacement : query;
        field.focus();
        field.select();
        watchLayout();
        find(original[0]);
    }

    function close() {
        observer?.disconnect();
        layout.text = null;
        marker?.remove();
        resetResults();
        clearUndo();
    }

    function dismiss() {
        showPanel(null);
        focusSource();
    }

    function selectMatches() {
        if (!editor || selectAll.disabled) return;
        editor.selection.fromJSON(ranges.map(aceRange));
        dismiss();
    }

    function shortcut(event) {
        if (event.isComposing || event.keyCode === 229 || event.shiftKey || event.defaultPrevented) return;
        const key = event.key.toLowerCase();
        if (event.key === 'Escape' && !panel.hidden) {
            event.preventDefault();
            event.stopPropagation();
            dismiss();
            return;
        }
        const replaceKey = (event.ctrlKey && !event.altKey && key === 'h') ||
            (event.metaKey && event.altKey && key === 'f');
        if (!replaceKey && !((event.ctrlKey || event.metaKey) && !event.altKey && key === 'f')) return;
        event.preventDefault();
        event.stopPropagation();
        if (panel.hidden || (!panel.contains(event.target) && index < 0)) showPanel(trigger, replaceKey);
        else {
            if (replaceKey) showReplacement(true);
            const field = replaceKey ? replacement : query;
            field.focus();
            field.select();
        }
    }

    source.addEventListener('scroll', moveMarker);
    source.addEventListener('focus', clearMarker);
    source.addEventListener('selectionchange', syncSelection);
    source.addEventListener('select', syncSelection);
    panel.addEventListener('focusin', function () {
        if (editor || point || index < 0) return;
        syncSelection();
        if (index >= 0) revealNative(...ranges[index]);
    });
    source.addEventListener('keydown', shortcut);
    panel.addEventListener('keydown', function (event) {
        if (event.isComposing || event.keyCode === 229) return;
        if (event.key !== 'Enter') return shortcut(event);
        if (event.target !== query && event.target !== replacement) return;
        event.preventDefault();
        event.stopPropagation();
        if (event.altKey && editor) selectMatches();
        else if (event.target === replacement) change(false);
        else advance(event.shiftKey ? -1 : 1);
    });
    query.addEventListener('input', event => {
        if (!event.isComposing) find(original[0]);
        else resetResults();
    });
    query.addEventListener('compositionend', () => find(original[0]));
    [sensitive, word, pattern, scope].forEach(button => {
        button.addEventListener('click', function () {
            button.setAttribute('aria-pressed', String(!pressed(button)));
            find(original[0]);
        });
    });
    steps.forEach(button => button.addEventListener('click', () => advance(Number(button.dataset.step))));
    toggle.addEventListener('click', () => showReplacement(replacePanel.hidden));
    replace.addEventListener('click', () => change(false));
    replaceAll.addEventListener('click', () => change(true));
    panel.querySelector('[data-close-find]').addEventListener('click', dismiss);
    selectAll.addEventListener('click', selectMatches);
    return {
        open, close,
        sourceChanged() {
            if (!changing && !panel.hidden) showPanel(null);
        },
        attach(instance) {
            clearMarker();
            editor = instance;
            selectAll.hidden = false;
            if (!panel.hidden) watchLayout();
            editor.selection.on('changeSelection', function () {
                if (editor.isFocused()) syncSelection();
            });
            editor.commands.addCommands([
                {name: 'find', bindKey: {win: 'Ctrl-F', mac: 'Command-F'}, exec: () => showPanel(trigger)},
                {name: 'replace', bindKey: {win: 'Ctrl-H', mac: 'Command-Option-F'}, exec: () => showPanel(trigger, true)}
            ]);
            editor.textInput.getElement().addEventListener('keydown', shortcut, true);
        }
    };
}
