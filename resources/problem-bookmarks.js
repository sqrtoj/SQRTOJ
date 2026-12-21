(function () {
    'use strict';

    var form = document.getElementById('bookmark-form');
    if (!form || !window.fetch || !window.AbortController || !window.SubmitEvent ||
        !('submitter' in SubmitEvent.prototype)) return;

    var messages = form.dataset;
    var status = form.querySelector('[role=status]');

    function displayError(button, message) {
        var id = button.id + '-error';
        var error = document.getElementById(id);
        if (!error) {
            error = document.createElement('span');
            error.id = id;
            error.className = 'bookmark-error';
            error.setAttribute('role', 'alert');
            var row = button.closest('tr');
            (row ? row.querySelector('.problem-name') : button.closest('.problem-title')).append(error);
            button.setAttribute('aria-describedby', id);
        }
        error.textContent = message;
    }

    function updateSavedList(button, saved) {
        var table = button.closest('#problem-table[data-saved]');
        if (table) {
            // Leave the row in place so Undo stays under the same pointer and keyboard focus.
            var count = document.getElementById('problem-count');
            count.textContent = String(Number(count.textContent) + (saved ? 1 : -1));
            button.closest('tr').querySelector('.problem-removed').hidden = saved;
            return;
        }
        var navigation = document.querySelector('.problem-navigation[data-saved]');
        if (!navigation) return;
        var position = navigation.querySelector('.problem-position');
        if (position) {
            position.hidden = !saved;
            navigation.querySelector('.problem-removed').hidden = saved;
        } else {
            // Saving alone does not prove that the other filters match again.
            navigation.querySelector('.problem-list-change').textContent = saved ? messages.saved : messages.removed;
        }
    }

    function confirmChange(button, saved) {
        var undo = button.querySelector('.bookmark-undo');
        if (undo) undo.remove();
        if (!saved) {
            undo = form.querySelector('template').content.firstElementChild.cloneNode(true);
            undo.classList.add('bookmark-undo');
            button.append(undo);
        }
        button.name = saved ? 'remove' : 'save';
        button.title = saved ? messages.remove : messages.undo;
        button.setAttribute('aria-pressed', String(saved));
        button.setAttribute('aria-label', (saved ? messages.save : messages.undo) + ' · ' + button.value);
        status.textContent = button.value + ' · ' + (saved ? messages.saved : messages.removed + ' ' + messages.undo);
        updateSavedList(button, saved);
    }

    form.addEventListener('submit', async function (event) {
        var button = event.submitter;
        if (!button || !button.matches('.bookmark')) return;
        event.preventDefault();
        if (button.hasAttribute('aria-busy')) return;

        var error = document.getElementById(button.id + '-error');
        if (error) error.remove();
        button.removeAttribute('aria-describedby');
        if (!navigator.onLine) {
            displayError(button, messages.offline);
            return;
        }
        var body = new FormData(form);
        body.set(button.name, button.value);
        var controller = new AbortController();
        var timeout = setTimeout(function () { controller.abort(); }, 15000);
        button.setAttribute('aria-busy', 'true');
        button.setAttribute('aria-disabled', 'true');
        try {
            var response = await fetch(form.action, {
                method: 'POST',
                body: body,
                mode: 'same-origin',
                signal: controller.signal,
                headers: {'X-Requested-With': 'XMLHttpRequest'}
            });
            if (response.redirected || response.status === 401 || response.status === 403) {
                displayError(button, messages.expired);
            } else if (response.status === 404) {
                displayError(button, messages.missing);
            } else {
                var result = response.ok && await response.json();
                if (result.code === button.value && result.saved === (button.name === 'save')) {
                    confirmChange(button, result.saved);
                } else {
                    displayError(button, messages.error);
                }
            }
        } catch (error) {
            displayError(button, navigator.onLine ? messages.error : messages.offline);
        } finally {
            clearTimeout(timeout);
            button.removeAttribute('aria-busy');
            button.removeAttribute('aria-disabled');
        }
    });
})();
