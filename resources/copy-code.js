(function () {
    'use strict';
    var messages = document.currentScript.dataset;
    var latestRequest = 0;
    var clearFeedback;

    function copySelection(text) {
        var previous = document.activeElement;
        var input = document.createElement('textarea');
        input.value = text;
        input.className = 'visually-hidden';
        input.readOnly = true;
        // Keep selection inside the viewport, even at the end of a long document.
        input.style.position = 'fixed';
        input.style.inset = '0 auto auto 0';
        (previous.closest('dialog[open]') || document.body).appendChild(input);
        try {
            input.focus({preventScroll: true});
            input.select();
            return document.execCommand('copy');
        } catch (error) {
            return false;
        } finally {
            input.remove();
            previous.focus({preventScroll: true});
        }
    }

    async function copy(text, isCurrent) {
        if (!text) return false;
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch (error) {
            // A delayed denial must not overwrite a more recent copy.
            return isCurrent() && copySelection(text);
        }
    }

    function report(button, label, resetText, copied) {
        label.textContent = copied ? messages.done : messages.failed;
        button.classList.toggle('copy-failed', !copied);
        clearFeedback = function () {
            clearTimeout(timer);
            label.textContent = resetText;
            button.classList.remove('copy-failed');
            clearFeedback = null;
        };
        var timer = setTimeout(clearFeedback, copied ? 1800 : 4000);
    }

    function bind(button, readText) {
        var status = button.dataset.copyStatus && document.getElementById(button.dataset.copyStatus);
        var label = status || button.querySelector('.copy-label') || button;
        button.hidden = false;
        label.setAttribute('aria-live', 'polite');
        button.addEventListener('click', async function () {
            var request = ++latestRequest;
            if (clearFeedback) clearFeedback();
            var text = readText();
            function isCurrent() {
                return request === latestRequest && button.isConnected && readText() === text;
            }
            var copied = await copy(text, isCurrent);
            if (isCurrent()) report(button, label, status ? '' : messages.copy, copied);
        });
    }

    function bindCode(button, code) {
        bind(button, function () { return code.isConnected ? code.textContent : ''; });
    }

    // Live reports insert freshly authorized diagnostics after the initial page load.
    window.bindCopyTargets = function (root) {
        root.querySelectorAll('button[data-copy-target]').forEach(function (button) {
            var code = root.querySelector(button.dataset.copyTarget);
            var original = button.dataset.original && document.getElementById(button.dataset.original);
            if (original) {
                var source = JSON.parse(original.textContent);
                original.remove();
                bind(button, function () { return source; });
            } else if (code && code.textContent) {
                bindCode(button, code);
            }
        });
    };
    window.bindCopyTargets(document);
    document.querySelectorAll('button[data-copy-link]').forEach(function (button) {
        bind(button, function () { return new URL(button.dataset.copyLink, location.href).href; });
    });

    if (!('samples' in messages)) return;

    function sampleActions(code, column) {
        // Keep the jump target in place when loading a URL with a sample fragment.
        var actions = column ? code.previousElementSibling : document.createElement('div');
        actions.className = 'sample-actions';
        var wrap = document.createElement('button');
        wrap.type = 'button';
        wrap.className = 'sample-wrap btn-ghost';
        wrap.textContent = messages.wrap;
        wrap.setAttribute('aria-pressed', 'false');
        wrap.addEventListener('click', function () {
            wrap.setAttribute('aria-pressed', String(wrap.getAttribute('aria-pressed') !== 'true'));
        });

        var button = document.createElement('button');
        button.className = 'btn-clipboard btn-ghost';
        button.type = 'button';
        button.dataset.done = messages.done;
        button.dataset.failed = messages.failed;
        var label = document.createElement('span');
        label.className = 'copy-label';
        label.textContent = messages.copy;
        button.append(label);
        if (column) {
            var number = column.parentNode.dataset.example;
            var task = column.closest('.contest-booklet article');
            var name = messages[column.dataset.sample] + (number ? ' ' + number : '');
            if (task) name += ' · ' + task.id.slice('task-'.length);
            var context = document.createElement('span');
            context.className = 'visually-hidden';
            context.textContent = ' · ' + name;
            button.append(context);
            wrap.setAttribute('aria-label', messages.wrap + ' · ' + name);
        }
        bindCode(button, code);
        actions.append(wrap, button);
        // Some browsers leave a partially visible button below the fold on Tab.
        actions.addEventListener('focusin', function (event) {
            var target = event.target;
            requestAnimationFrame(function () {
                if (target === document.activeElement && target.matches(':focus-visible')) {
                    target.scrollIntoView({block: 'nearest', inline: 'nearest'});
                }
            });
        });
        return actions;
    }

    // Comments can be replaced with a new revision after page load.
    window.add_code_copy_buttons = function (container) {
        var root = container.jquery ? container[0] : container;
        if (!root) return;
        root.querySelectorAll('pre').forEach(function (pre) {
            if (pre.closest('.copy-clipboard, .source-wrap, .martor, .martor-preview, .ace_editor')) return;
            var column = pre.matches(':is([data-sample="input"], [data-sample="output"]) > .sample-actions + pre')
                ? pre.parentNode : null;
            var code = column ? pre : pre.querySelector(':scope > code');
            if (!code) return;
            if (column) {
                sampleActions(code, column);
                column.classList.add('copy-clipboard');
                return;
            }
            var wrapper = document.createElement('div');
            wrapper.className = 'copy-clipboard';
            pre.before(wrapper);
            wrapper.append(sampleActions(code), pre);
        });
    };
    window.add_code_copy_buttons(document);
})();
