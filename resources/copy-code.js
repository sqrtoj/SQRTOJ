(function () {
    'use strict';
    var messages = document.currentScript.dataset;

    function copySelection(text) {
        var previous = document.activeElement;
        var input = document.createElement('textarea');
        input.value = text;
        input.className = 'visually-hidden';
        input.readOnly = true;
        (previous.closest('dialog[open]') || document.body).appendChild(input);
        input.select();
        try {
            return document.execCommand('copy');
        } catch (error) {
            return false;
        } finally {
            input.remove();
            previous.focus({preventScroll: true});
        }
    }

    async function copy(text) {
        if (!text) return false;
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch (error) {
            return copySelection(text);
        }
    }

    function bind(button, readText) {
        var status = button.dataset.copyStatus && document.getElementById(button.dataset.copyStatus);
        var label = status || button.querySelector('.copy-label') || button;
        var timer;
        button.hidden = false;
        label.setAttribute('aria-live', 'polite');
        button.addEventListener('click', async function () {
            var text = readText();
            var copied = await copy(text);
            if (!button.isConnected || readText() !== text) return;
            clearTimeout(timer);
            label.textContent = copied ? messages.done : messages.failed;
            button.classList.toggle('copy-failed', !copied);
            timer = setTimeout(function () {
                label.textContent = status ? '' : messages.copy;
                button.classList.remove('copy-failed');
            }, copied ? 1800 : 4000);
        });
    }

    document.querySelectorAll('button[data-copy-target]').forEach(function (button) {
        var code = document.querySelector(button.dataset.copyTarget);
        var original = button.dataset.original && document.getElementById(button.dataset.original);
        if (original) {
            var source = JSON.parse(original.textContent);
            original.remove();
            bind(button, function () { return source; });
        } else if (code) {
            bind(button, function () { return code.textContent; });
        }
    });
    document.querySelectorAll('button[data-copy-link]').forEach(function (button) {
        bind(button, function () { return new URL(button.dataset.copyLink, location.href).href; });
    });

    if (!('samples' in messages)) return;
    // Comments can be replaced with a new revision after page load.
    window.add_code_copy_buttons = function (container) {
        var root = container.jquery ? container[0] : container;
        if (!root) return;
        root.querySelectorAll('pre > code').forEach(function (code) {
            var pre = code.parentNode;
            if (pre.closest('.copy-clipboard, .source-wrap, .martor, .martor-preview, .ace_editor')) return;
            var wrapper = document.createElement('div');
            wrapper.className = 'copy-clipboard';
            var button = document.createElement('button');
            button.className = 'btn-clipboard btn-ghost';
            button.type = 'button';
            button.textContent = messages.copy;
            pre.before(wrapper);
            wrapper.append(pre, button);
            bind(button, function () { return code.textContent; });
        });
    };
    window.add_code_copy_buttons(document);
})();
