// A status page handles its own live verdict. Other pages watch only the
// signed-in user's recent pending IDs, with no background timer when idle.
(function () {
    'use strict';
    var notice = document.getElementById('verdict-notice');
    var link = notice.querySelector('a');
    var button = notice.querySelector('button');
    var more = button.querySelector('span');
    var queue = [];
    var current = document.querySelector('.judging-status');
    var key = 'sqrtoj.pending.' + notice.dataset.user;
    var expiry = 30 * 60 * 1000;
    var memory = {};
    var persistent = true;
    var timer;
    var inFlight = false;
    var failures = 0;
    var previous;

    function read() {
        var entries = memory;
        if (persistent) {
            try { entries = JSON.parse(localStorage.getItem(key) || '{}'); }
            catch (error) { entries = memory; }
        }
        if (!entries || typeof entries !== 'object' || Array.isArray(entries)) return {};
        var now = Date.now();
        Object.keys(entries).forEach(function (id) {
            var time = entries[id];
            if (!/^[1-9]\d*$/.test(id) || !Number.isFinite(time) || time <= now - expiry || time > now) {
                delete entries[id];
            }
        });
        return entries;
    }

    function track(id, pending) {
        if (!/^[1-9]\d*$/.test(id)) return;
        var entries = read();
        if (Boolean(entries[id]) === pending) return;
        if (pending) entries[id] = Date.now();
        else delete entries[id];
        var ids = Object.keys(entries).sort(function (a, b) { return entries[a] - entries[b]; });
        ids.slice(0, -10).forEach(function (old) { delete entries[old]; });
        memory = entries;
        if (persistent) {
            try {
                if (ids.length) localStorage.setItem(key, JSON.stringify(entries));
                else localStorage.removeItem(key);
            } catch (error) {
                // A full quota may still allow reads. Never replace the tab's newer state with stale IDs.
                persistent = false;
            }
        }
        schedule();
    }

    function present() {
        var remaining = queue.length - 1;
        more.hidden = !remaining;
        more.textContent = remaining ? '+' + remaining : '';
        button.setAttribute('aria-label', remaining ? button.dataset.next + ' (+' + remaining + ')' : button.dataset.close);
        if (link.getAttribute('href') === queue[0].href && !notice.hidden) return;
        link.setAttribute('href', queue[0].href);
        notice.hidden = false;
        link.querySelector('span').textContent = queue[0].text;
    }

    function dismiss() {
        queue.shift();
        if (queue.length) return present();
        notice.hidden = true;
        if (previous && previous.isConnected) previous.focus({preventScroll: true});
    }

    notice.addEventListener('focusin', function (event) {
        if (!notice.contains(event.relatedTarget)) previous = event.relatedTarget;
    });
    button.addEventListener('click', dismiss);
    notice.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') dismiss();
    });

    async function check(id) {
        try {
            var html = await $.ajax({
                url: notice.dataset.url, data: {id: id, show_problem: 0},
                dataType: 'text', timeout: 12000, cache: false
            });
            var fragment = document.createElement('template');
            fragment.innerHTML = html;
            var result = fragment.content.querySelector('.sub-result');
            if (!result || result.dataset.id !== id || !['0', '1'].includes(result.dataset.graded)) {
                ++failures;
                return;
            }
            if (!result.matches('a[data-status-link][href]')) return track(id, false);
            if (result.dataset.graded === '1') {
                var href = result.getAttribute('href');
                var url = new URL(href, location.href);
                if (url.origin !== location.origin || !url.pathname.endsWith('/submission/' + id) ||
                        !result.dataset.verdict) {
                    ++failures;
                    return;
                }
                var score = result.querySelector('.score');
                var text = '#' + id + ' · ' + result.dataset.verdict + (score ? ' · ' + score.textContent.trim() : '');
                track(id, false);
                if (queue.some(function (item) { return item.href === href; })) return;
                if (queue.length === 10) queue.splice(1, 1);
                queue.push({href: href, text: text});
                present();
            }
        } catch (error) {
            if ([400, 401, 403, 404, 410].includes(error.status)) track(id, false);
            else ++failures;
        }
    }

    function schedule() {
        clearTimeout(timer);
        if (document.hidden || !navigator.onLine || inFlight) return;
        var ids = Object.keys(read()).filter(function (id) { return !current || id !== current.dataset.id; }).slice(-10);
        if (!ids.length) return;
        timer = setTimeout(async function () {
            if (document.hidden || !navigator.onLine) return;
            inFlight = true;
            var before = failures;
            await Promise.all(ids.map(check));
            if (before === failures) failures = 0;
            inFlight = false;
            schedule();
        }, Math.min(30000, 3000 * Math.pow(2, failures)));
    }

    window.trackSubmission = track;
    if (current) track(current.dataset.id, current.querySelector('.result-summary').dataset.graded !== '1');
    schedule();
    document.addEventListener('visibilitychange', schedule);
    window.addEventListener('online', schedule);
    window.addEventListener('pageshow', schedule);
    window.addEventListener('storage', function (event) {
        if (event.key === key || event.key === null) schedule();
    });
})();
