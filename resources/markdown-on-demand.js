(function () {
    'use strict';

    // Only consume the widget's server-rendered media in the head. User Markdown can also contain HTML.
    var media = document.head.querySelector('template#markdown-media')?.content;
    if (!media) return;
    var sharedTools = document.head.querySelector('template#markdown-tools');
    var loaded = new Map();

    function loadAsset(asset, deadline) {
        var script = asset.tagName === 'SCRIPT';
        var url = asset.getAttribute(script ? 'src' : 'href');
        if (loaded.has(url)) return loaded.get(url);
        var source = new URL(url, document.baseURI);
        if (!script && Array.from(document.styleSheets).some(function (sheet) {
            return sheet.href === source.href && !sheet.disabled;
        })) return Promise.resolve();
        var remaining = deadline - performance.now();
        if (remaining <= 0) return Promise.reject(new Error('Editor load timed out'));
        var request = new Promise(function (resolve, reject) {
            var node = document.createElement(script ? 'script' : 'link');
            // Browsers may share a stalled request even after its element was removed.
            if (asset.dataset.retry && source.origin === location.origin) {
                source.searchParams.set('retry', asset.dataset.retry);
            }
            var timer = setTimeout(function () {
                asset.dataset.retry = String(Date.now());
                failed();
            }, remaining);
            function detach() {
                clearTimeout(timer);
                // A late error from a timed-out request must not evict a successful retry.
                node.onload = node.onerror = null;
            }
            function failed() {
                detach();
                node.remove();
                loaded.delete(url);
                reject(new Error('Editor asset unavailable'));
            }
            node.onerror = failed;
            node.onload = function () {
                detach();
                resolve();
            };
            if (script) node.src = source.href;
            else {
                node.rel = 'stylesheet';
                node.href = source.href;
            }
            document.head.appendChild(node);
        });
        loaded.set(url, request);
        return request;
    }

    async function loadScripts(deadline) {
        // Ace modes depend on the core. A failed dependency must not execute its dependents.
        for (var asset of media.querySelectorAll('script[src]')) await loadAsset(asset, deadline);
        if (!window.ace?.edit || !(window.jQuery || window.django?.jQuery)?.fn.martor) {
            loaded.clear();
            throw new Error('Editor unavailable');
        }
    }

    function syncPendingFields(root) {
        root?.querySelectorAll('.main-martor[data-deferred]').forEach(function (widget) {
            var name = widget.querySelector('textarea.martor').name;
            if (widget.dataset.fieldName === name) return;
            widget.classList.replace('main-martor-' + widget.dataset.fieldName, 'main-martor-' + name);
            widget.dataset.fieldName = name;
        });
    }

    // Before the first request there is no Martor formset handler. Django 3
    // renumbers the survivors only after dispatching formset:removed.
    if (sharedTools && window.django?.jQuery) {
        var admin = window.django.jQuery(document);
        admin.on('formset:added', function (event, row) {
            if (!window.Martor) syncPendingFields(row[0]);
        });
        admin.on('formset:removed', function (event, row, prefix) {
            if (!window.Martor) queueMicrotask(function () {
                syncPendingFields(document.getElementById(prefix + '-group'));
            });
        });
    }

    function inlineTools(name) {
        var controls = sharedTools.content.cloneNode(true);
        controls.querySelector('.martor-field').classList.replace('martor-field-__field__', 'martor-field-' + name);
        ['id', 'aria-controls', 'aria-labelledby'].forEach(function (key) {
            controls.querySelectorAll('[' + key + ']').forEach(function (node) {
                node.setAttribute(key, node.getAttribute(key).replace('__field__', name));
            });
        });
        return controls;
    }

    function openEditor(widget, field, preview) {
        var $ = window.jQuery || window.django.jQuery;
        var start = field.selectionStart;
        var end = field.selectionEnd;
        var backward = field.selectionDirection === 'backward';
        var tools = widget.querySelector('template.markdown-tools');
        var controls = sharedTools ? inlineTools(field.name) : tools.content.cloneNode(true);
        if (sharedTools) $(widget).data('field-name', field.name);
        var elements = Array.from(controls.children);
        widget.append(controls);
        try {
            $(widget).martor();
            var editor = $(widget).data('martor').editor;
            editor.selection.setRange({
                start: editor.session.doc.indexToPosition(start),
                end: editor.session.doc.indexToPosition(end)
            }, backward);
            if (preview) {
                var tab = widget.querySelectorAll('[role=tab]')[1];
                tab.click();
                tab.focus();
            } else {
                editor.resize();
                editor.focus();
            }
        } catch (error) {
            // Retry on fresh controls. Keep the native field and its current selection.
            $(widget).data('martor')?.destroy();
            elements.forEach(function (element) { element.remove(); });
            field.style.removeProperty('display');
            field.setSelectionRange(start, end, backward ? 'backward' : 'forward');
            throw error;
        }
        tools?.remove();
        widget.querySelector('.markdown-actions').hidden = true;
    }

    async function activate(button) {
        var actions = button.parentElement;
        if (actions.hasAttribute('aria-busy')) return;
        var widget = actions.closest('.main-martor');
        var field = widget.querySelector('textarea.martor');
        var status = actions.querySelector('[role=status]');
        var retry = actions.querySelector('[data-retry]');
        if (button !== retry) retry.dataset.retry = button.hasAttribute('data-preview') ? 'preview' : 'format';
        var changed = false;
        function keepWriting() { changed = true; }
        field.addEventListener('input', keepWriting);
        field.addEventListener('compositionstart', keepWriting);
        actions.setAttribute('aria-busy', 'true');
        status.textContent = status.dataset.loading;
        try {
            var deadline = performance.now() + 12000;
            var styles = Array.from(media.querySelectorAll('link[rel=stylesheet]'), function (asset) {
                return loadAsset(asset, deadline);
            });
            await Promise.all(styles.concat(loadScripts(deadline)));
            // A late response must not replace an active composition, reopen a cancelled reply or steal focus.
            if (changed || !field.isConnected || !field.getClientRects().length ||
                (document.activeElement !== document.body && !actions.contains(document.activeElement))) return;
            openEditor(widget, field, retry.dataset.retry === 'preview');
        } catch (error) {
            status.textContent = status.dataset.error;
            retry.hidden = false;
        } finally {
            field.removeEventListener('input', keepWriting);
            field.removeEventListener('compositionstart', keepWriting);
            actions.removeAttribute('aria-busy');
            if (status.textContent === status.dataset.loading) {
                status.textContent = '';
                if (document.activeElement === retry) actions.querySelector('[data-format]').focus();
                retry.hidden = true;
            }
        }
    }

    document.querySelectorAll('.main-martor[data-deferred] .markdown-actions').forEach(function (actions) {
        actions.hidden = false;
    });
    document.addEventListener('click', function (event) {
        var button = event.target.closest('.main-martor[data-deferred] > .markdown-actions > button');
        if (button) activate(button);
    });
}());
