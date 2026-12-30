(function () {
    'use strict';

    var root = document.querySelector('.ticket-container');
    var data = root.dataset;
    var status = root.querySelector('[data-state=open]');
    var failure = root.querySelector('.ticket-info .field-error');

    function setState(button, value) {
        button.dataset.value = value ? 'yes' : 'no';
        button.textContent = value ? button.dataset.yesLabel : button.dataset.noLabel;
        if (button === status) {
            root.querySelector('.ticket-state').textContent = value ? data.open : data.closed;
        } else {
            root.querySelector('.ticket-contribution').hidden = !value;
        }
    }

    root.querySelectorAll('[data-state]').forEach(function (button) {
        button.hidden = false;
        button.addEventListener('click', function () {
            if (button.getAttribute('aria-busy')) return;
            if (!navigator.onLine) {
                failure.textContent = data.failure;
                return;
            }
            var previous = button.dataset.value;
            failure.textContent = '';
            button.setAttribute('aria-busy', 'true');
            $.ajax({type: 'POST', url: button.dataset[previous], timeout: 15000}).done(function (response, statusText, xhr) {
                if (xhr.status !== 204) {
                    failure.textContent = data.failure;
                    return;
                }
                if (button.dataset.value === previous) setState(button, previous === 'no');
            }).fail(function (response) {
                failure.textContent = response.status === 400 && response.getResponseHeader('Content-Type')?.startsWith('text/plain')
                    ? response.responseText : data.failure;
            }).always(function () {
                button.removeAttribute('aria-busy');
            });
        });
    });

    var dialog = root.querySelector('.ticket-notes');
    if (dialog && dialog.showModal) {
        var form = dialog.querySelector('form');
        var save = form.querySelector('[type=submit]');
        var feedback = form.querySelector('[role=alert]');
        var cancel = form.querySelector('[data-dismiss]');
        var editNotes = root.querySelector('#edit-ticket-notes');
        editNotes.setAttribute('aria-haspopup', 'dialog');
        editNotes.addEventListener('click', function (event) {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            feedback.textContent = '';
            dialog.showModal();
            form.elements.notes.focus();
        });
        cancel.addEventListener('click', function () { dialog.close(); });
        form.addEventListener('submit', function (event) {
            event.preventDefault();
            if (save.disabled) return;
            if (!navigator.onLine) {
                feedback.textContent = data.failure;
                return;
            }
            save.disabled = true;
            feedback.textContent = '';
            var draft = draftSnapshot(form);
            $.ajax({
                type: 'POST', url: form.action, data: $(form).serialize(), dataType: 'json', timeout: 15000
            }).done(function (result) {
                if (typeof result?.notes !== 'string') {
                    feedback.textContent = data.failure;
                    return;
                }
                var notes = root.querySelector('#ticket-notes');
                notes.textContent = result.notes || notes.dataset.empty;
                trackDraft(form, draft);
                if (draftSnapshot(form) === draft) dialog.close();
            }).fail(function () {
                feedback.textContent = data.failure;
            }).always(function () { save.disabled = false; });
        });
    }

    var reply = root.querySelector('#ticket-reply');
    if (reply) {
        document.querySelector('a[href="#ticket-reply"]').addEventListener('click', function (event) {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            var field = reply.querySelector('.ace_text-input') || reply.querySelector('textarea');
            if (!field || !field.getClientRects().length) return;
            event.preventDefault();
            reply.scrollIntoView({block: 'nearest'});
            field.focus({preventScroll: true});
        });
    }

    if (!window.event_dispatcher) return;
    var notify = setupTicketUpdates();
    var messages = root.querySelector('#messages');
    var reload = root.querySelector('#message-reload');
    var retry = reload.querySelector('button');
    var pending = new Set();
    var missing = new Set();

    function receive(id, result) {
        var fragment = document.createElement('template');
        fragment.innerHTML = result.message;
        var message = fragment.content.firstElementChild;
        if (!message || message.id !== 'message-' + id || !message.matches('.ticket-message')) {
            missing.add(id);
            return;
        }
        var next = Array.from(messages.children).find(function (item) {
            return Number(item.id.slice('message-'.length)) > id;
        });
        messages.insertBefore(message, next || null);
        missing.delete(id);
        if (!missing.size && document.activeElement === retry) message.focus();
        prepareDiscussionContent(message);
        if (window.register_time) register_time($(message).find('.time-with-rel'));
        if (result.notification) notify(data.id, result.notification.title, result.notification.body);
    }

    function loadMessage(id) {
        if (pending.has(id) || document.getElementById('message-' + id)) return;
        pending.add(id);
        $.ajax({
            url: data.messageUrl, data: {message: id}, dataType: 'json', timeout: 12000
        }).done(function (result) {
            if (typeof result?.message === 'string') receive(id, result);
            else missing.add(id);
        }).fail(function () {
            missing.add(id);
        }).always(function () {
            pending.delete(id);
            reload.hidden = !missing.size;
            if (!pending.size) retry.removeAttribute('aria-busy');
        });
    }

    retry.addEventListener('click', function () {
        if (!navigator.onLine || retry.hasAttribute('aria-busy')) return;
        retry.setAttribute('aria-busy', 'true');
        missing.forEach(loadMessage);
    });
    event_dispatcher.on('ticket-' + data.id, function (event) {
        if (event?.type === 'ticket-status' && typeof event.open === 'boolean') {
            if (event.open === (status.dataset.value === 'yes')) return;
            setState(status, event.open);
            notify(data.id, (event.open ? data.reopened : data.resolved) + data.title);
        } else if (event?.type === 'ticket-message' && Number.isSafeInteger(event.message) && event.message > 0) {
            loadMessage(event.message);
        }
    });
}());
