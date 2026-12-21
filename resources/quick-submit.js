(function () {
    'use strict';
    var dialog = document.getElementById('quick-submit');
    var panel = dialog.querySelector('.quick-submit-content');
    var title = dialog.querySelector('h2');
    var body = dialog.querySelector('#quick-submit-body');
    var closeButton = dialog.querySelector('#quick-submit-close');
    var floatButton = dialog.querySelector('#quick-submit-float');
    var fullLink = dialog.querySelector('#quick-submit-full');
    var loading = dialog.querySelector('template');
    var opener, solution, floating;

    function restorePanel() {
        if (!floating) return;
        floating = null;
        dialog.prepend(panel);
        floatButton.setAttribute('aria-label', dialog.dataset.open);
        if (opener) {
            dialog.showModal();
            floatButton.focus();
        }
    }

    function dismiss() {
        if (solution && !solution.canClose()) return;
        var previous = opener;
        opener = null;
        solution = null;
        if (floating) {
            floating.close();
            restorePanel();
        }
        dialog.close();
        body.replaceChildren();
        if (previous && previous.isConnected) previous.focus();
    }

    function open(button) {
        if (floating) {
            floating.focus();
            return;
        }
        var url = button.dataset.submitUrl;
        if (!dialog.showModal) {
            location.assign(url);
            return;
        }
        opener = button;
        title.textContent = dialog.dataset.title + ' · ' + button.dataset.problemName;
        fullLink.href = url;
        var slot = document.createElement('div');
        slot.id = 'quick-solution';
        body.replaceChildren(slot);
        dialog.showModal();
        mountSolutionForm(slot, url, loading, function (loaded) {
            solution = loaded;
        }, function (statusUrl) { location.assign(statusUrl); });
    }

    document.querySelectorAll('.contest-quick-submit').forEach(function (button) {
        button.addEventListener('click', function () { open(button); });
    });
    closeButton.addEventListener('click', dismiss);
    dialog.addEventListener('cancel', function (event) {
        event.preventDefault();
        dismiss();
    });
    dialog.addEventListener('click', function (event) {
        if (event.target === dialog) dismiss();
    });
    window.addEventListener('beforeunload', function (event) {
        if (!solution || !solution.dirty()) return;
        event.preventDefault();
        event.returnValue = '';
    });
    floatButton.hidden = !window.documentPictureInPicture;
    floatButton.addEventListener('click', async function () {
        if (floating) {
            floating.close();
            restorePanel();
            return;
        }
        floatButton.disabled = true;
        try {
            var win = await window.documentPictureInPicture.requestWindow({width: 460, height: 680});
            if (!opener) return win.close();
            floating = win;
            copySolutionStyles(win.document);
            dialog.close();
            win.document.body.appendChild(panel);
            floatButton.setAttribute('aria-label', dialog.dataset.close);
            win.addEventListener('pagehide', restorePanel, {once: true});
            win.addEventListener('keydown', function (event) {
                if (event.key === 'Escape') win.close();
            });
        } catch (error) {
            floatButton.hidden = true;
            fullLink.focus();
        } finally {
            floatButton.disabled = false;
        }
    });
})();
