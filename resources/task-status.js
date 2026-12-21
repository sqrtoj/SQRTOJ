(function () {
    'use strict';

    const panel = document.querySelector('.task-status');
    const stage = document.getElementById('task-stage');
    const bar = panel.querySelector('progress');
    const count = document.getElementById('task-count');
    const refresh = document.getElementById('task-refresh');
    const retry = document.getElementById('task-retry');
    const error = document.getElementById('task-error');
    let finished = false;
    let timer;
    let request;
    let backoff = 1000;

    function render(status) {
        const success = status.code === 'SUCCESS';
        finished = success || status.code === 'FAILURE';
        const label = finished ? (success ? panel.dataset.complete : panel.dataset.failed) :
            status.stage || panel.dataset.working;
        if (stage.textContent.trim() !== label) stage.textContent = label;
        bar.hidden = finished;
        count.hidden = finished || !(status.total > 0 && Number.isFinite(status.done));
        if (count.hidden) {
            bar.removeAttribute('value');
        } else {
            bar.max = status.total;
            bar.value = Math.max(0, Math.min(status.total, status.done));
            count.textContent = bar.value + ' / ' + bar.max;
        }
        if (finished) {
            document.getElementById('task-message')?.remove();
            if (document.activeElement === refresh) refresh.nextElementSibling.focus();
            refresh.hidden = true;
            error.textContent = status.error || '';
            error.hidden = !status.error;
            if (success && panel.dataset.redirect) window.location.replace(panel.dataset.redirect);
        }
    }

    function schedule(delay) {
        clearTimeout(timer);
        if (!finished && !document.hidden && navigator.onLine && !request) {
            timer = setTimeout(update, delay);
        }
    }

    async function update() {
        const controller = new AbortController();
        request = controller;
        const timeout = setTimeout(() => controller.abort(), 15000);
        let delay = 1000;
        try {
            const response = await fetch(panel.dataset.statusUrl, {
                cache: 'no-store', signal: controller.signal, redirect: 'manual',
            });
            if (response.type === 'opaqueredirect' || [401, 403].includes(response.status)) {
                finished = true;
                retry.hidden = true;
                error.textContent = panel.dataset.session;
                error.hidden = refresh.hidden = false;
                return;
            }
            if (!response.ok) throw new Error();
            const status = await response.json();
            if (!['WORKING', 'PROGRESS', 'SUCCESS', 'FAILURE'].includes(status.code)) throw new Error();
            retry.hidden = true;
            if (document.activeElement !== refresh) refresh.hidden = true;
            backoff = 1000;
            render(status);
        } catch (failure) {
            // The last confirmed count remains visible while the status endpoint is unavailable.
            retry.hidden = !navigator.onLine;
            refresh.hidden = false;
            delay = backoff;
            backoff = Math.min(backoff * 2, 30000);
        } finally {
            clearTimeout(timeout);
            request = null;
            schedule(delay);
        }
    }

    refresh.addEventListener('click', event => {
        if (finished || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        schedule(0);
    });
    window.addEventListener('offline', () => {
        clearTimeout(timer);
        retry.hidden = true;
    });
    window.addEventListener('online', () => schedule(0));
    document.addEventListener('visibilitychange', () => schedule(0));
    window.addEventListener('pageshow', event => { if (event.persisted) schedule(0); });
    window.addEventListener('pagehide', () => {
        clearTimeout(timer);
        request?.abort();
    });
    refresh.hidden = true;
    schedule(500);
}());
