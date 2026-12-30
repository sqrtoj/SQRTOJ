jQuery(function ($) {
    'use strict';

    const bar = document.getElementById('statement-format');
    const input = document.getElementById('id_description');
    const widget = input.closest('.main-martor');
    const editor = $(widget).data('martor')?.editor;
    const actions = bar.querySelectorAll('[data-format]');
    const cancel = bar.querySelector('[data-cancel]');
    const undo = bar.querySelector('[data-undo]');
    const status = bar.querySelector('[role=status]');
    const labels = bar.dataset;
    let pending;
    let original;
    let opener;

    if (editor) {
        const toolbar = widget.querySelector('.martor-toolbar');
        actions.forEach(button => {
            button.tabIndex = -1;
            toolbar.append(button);
        });
        toolbar.after(bar);
    } else {
        input.after(bar);
        bar.hidden = false;
    }

    function feedback(text, error = false) {
        status.textContent = text;
        status.classList.toggle('field-error', error);
        bar.hidden = Boolean(editor && !text && !pending && !original);
    }

    function setBusy(busy) {
        actions.forEach(button => button.setAttribute('aria-disabled', String(busy)));
        if (!busy && document.activeElement === cancel) opener.focus();
        cancel.hidden = !busy;
    }

    function replace(text, selection) {
        if (editor) {
            // Replace as a single Ace edit so Ctrl+Z still reaches the earlier history.
            const doc = editor.session.getDocument();
            editor.session.markUndoGroup();
            doc.replace({start: {row: 0, column: 0}, end: doc.indexToPosition(doc.getValue().length)}, text);
            editor.session.markUndoGroup();
            editor.selection.fromJSON(selection);
        } else {
            input.value = text;
            input.setSelectionRange(selection.start, selection.end);
            input.dispatchEvent(new Event('input', {bubbles: true}));
        }
    }

    function edited() {
        if (original || !pending && status.textContent) {
            original = null;
            undo.hidden = true;
            feedback('');
        }
    }
    if (editor) editor.on('change', edited);
    else input.addEventListener('input', edited);

    function format(event) {
        if (pending) return;
        const description = input.value;
        if (!description.trim()) return feedback(labels.empty, true);
        if (!navigator.onLine) return feedback(labels.offline, true);
        const button = event.currentTarget;
        if (button.dataset.consent && !window.confirm(button.dataset.consent)) return;
        opener = button;
        setBusy(true);
        feedback(labels.progress);
        undo.hidden = true;
        // The shared preview endpoint is read-only for both modes. Only Update saves the form.
        pending = $.ajax({
            url: labels.url,
            type: 'POST',
            contentType: 'application/json',
            dataType: 'json',
            data: JSON.stringify({description, mode: button.dataset.format}),
            timeout: 60000
        }).done(function (data) {
            if (input.value !== description) return feedback(labels.changed, true);
            if (!data || typeof data.description !== 'string' || !data.description.trim()) return feedback(labels.failed, true);
            if (description === data.description) return feedback(data.warning || labels.same);
            const selection = editor ? editor.selection.toJSON() : {start: input.selectionStart, end: input.selectionEnd};
            replace(data.description, selection);
            original = {description, selection};
            feedback([data.warning, labels.done].filter(Boolean).join(' '));
        }).fail(function (response, reason) {
            if (reason === 'abort') feedback('');
            else feedback(navigator.onLine ? labels.failed : labels.offline, true);
        }).always(function () {
            pending = null;
            setBusy(false);
            undo.hidden = !original;
            if (!status.textContent) feedback('');
        });
    }

    actions.forEach(button => button.addEventListener('click', format));
    cancel.addEventListener('click', () => pending?.abort());
    undo.addEventListener('click', () => {
        if (pending || !original) return;
        replace(original.description, original.selection);
        feedback(labels.restored);
        opener.focus();
    });
    input.form.addEventListener('submit', () => pending?.abort());
});
