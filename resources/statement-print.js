(function () {
    'use strict';

    const link = document.getElementById('pdf_button');
    const progress = document.getElementById('print-progress');
    const error = document.getElementById('print-error');
    let frame;

    function loadStatement() {
        return new Promise((resolve, reject) => {
            frame = document.createElement('iframe');
            frame.id = 'raw_problem';
            frame.title = link.dataset.title;
            frame.tabIndex = -1;
            frame.onload = function () {
                try {
                    // Login, permission and error pages do not export this promise.
                    const ready = frame.contentWindow.handoutReady;
                    if (!ready) return reject();
                    ready.then(resolve, reject);
                } catch (exception) {
                    reject(exception);
                }
            };
            frame.src = link.href;
            document.body.append(frame);
        });
    }

    link.addEventListener('click', async function (event) {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button) return;
        event.preventDefault();
        if (!progress.hidden) return;
        progress.hidden = false;
        error.hidden = true;
        link.setAttribute('aria-busy', 'true');
        let timeout;
        try {
            if (!frame) {
                const deadline = new Promise((resolve, reject) => { timeout = setTimeout(reject, 15000); });
                if (!await Promise.race([loadStatement(), deadline])) throw new Error('Incomplete statement');
            }
            frame.contentWindow.print();
        } catch (exception) {
            frame.remove();
            frame = null;
            error.hidden = false;
        } finally {
            clearTimeout(timeout);
            link.removeAttribute('aria-busy');
            progress.hidden = true;
        }
    });
}());
