(function () {
    'use strict';

    var list = document.getElementById('judge-status');
    var controls = document.getElementById('judge-refresh');
    var refresh = controls.querySelector('button');
    var message = controls.querySelector('[role=status]');
    var checked = controls.querySelector('time');
    var clock = new Intl.DateTimeFormat(document.documentElement.lang, {timeStyle: 'medium'});
    var timer;
    var request;

    function timestamp() {
        var now = new Date();
        checked.dateTime = now.toISOString();
        checked.textContent = clock.format(now);
    }

    function update(html) {
        var fragment = document.createElement('template');
        fragment.innerHTML = html.trim();
        var next = fragment.content;
        if (!next.firstElementChild?.matches('.judge-row, .judge-empty')) throw new Error('Unexpected response');

        var active = list.contains(document.activeElement) && document.activeElement.id;
        list.querySelectorAll('details[open] > summary').forEach(function (summary) {
            var match = next.getElementById(summary.id);
            if (match) match.parentElement.open = true;
        });
        list.replaceChildren(next);
        if (active) (document.getElementById(active) || refresh).focus({preventScroll: true});
    }

    function schedule() {
        clearTimeout(timer);
        if (!document.hidden && navigator.onLine) timer = setTimeout(load, 10000);
    }

    async function load() {
        if (request || document.hidden || !navigator.onLine) return;
        clearTimeout(timer);
        var controller = new AbortController();
        request = controller;
        var timeout = setTimeout(function () { controller.abort(); }, 10000);
        list.setAttribute('aria-busy', 'true');
        refresh.setAttribute('aria-disabled', 'true');
        if (document.activeElement === refresh) message.textContent = list.dataset.loading;
        try {
            var response = await fetch(list.dataset.url, {signal: controller.signal, cache: 'no-store'});
            if (!response.ok || response.redirected) throw new Error('Status unavailable');
            var html = await response.text();
            if (request !== controller) return;
            update(html);
            timestamp();
            message.textContent = '';
            schedule();
        } catch (error) {
            if (request === controller) message.textContent = list.dataset.stale;
        } finally {
            clearTimeout(timeout);
            if (request === controller) finish();
        }
    }

    function finish() {
        request = null;
        list.removeAttribute('aria-busy');
        refresh.setAttribute('aria-disabled', String(!navigator.onLine));
    }

    function pause() {
        clearTimeout(timer);
        if (request) request.abort();
        finish();
        if (!navigator.onLine) message.textContent = list.dataset.stale;
    }

    controls.hidden = false;
    timestamp();
    refresh.addEventListener('click', load);
    document.addEventListener('visibilitychange', function () { if (document.hidden) pause(); else load(); });
    window.addEventListener('offline', pause);
    window.addEventListener('online', load);
    window.addEventListener('pagehide', pause);
    window.addEventListener('pageshow', function (event) { if (event.persisted) load(); });
    if (navigator.onLine) schedule();
    else pause();
})();
