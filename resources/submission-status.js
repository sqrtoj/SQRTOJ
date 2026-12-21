(function () {
    'use strict';
    var panel = document.querySelector('.judging-status');
    var list = panel.querySelector('#test-cases');
    var abort = panel.querySelector('#abort-button');
    var notice = panel.querySelector('.judging-notice');
    var label = notice.querySelector('[role=status]');
    var retry = notice.querySelector('button');
    var pending = list.querySelector('.result-summary').dataset.graded !== '1';
    var timer;
    var loading = false;
    var requested = false;
    var failures = 0;

    function setExpanded(button, expanded) {
        button.setAttribute('aria-expanded', String(expanded));
        document.getElementById(button.getAttribute('aria-controls')).hidden = !expanded;
    }

    function filterCases(enabled) {
        var toggle = list.querySelector('#failed-only');
        if (!toggle) return;
        toggle.hidden = false;
        toggle.setAttribute('aria-pressed', String(enabled));
        list.querySelectorAll('.testcase-table-scroll').forEach(function (table) {
            var visible = false;
            table.querySelectorAll('.case-row').forEach(function (row) {
                row.hidden = enabled && !row.hasAttribute('data-failed');
                visible = visible || !row.hidden;
                var feedback = row.nextElementSibling;
                if (feedback && feedback.matches('.case-feedback')) {
                    feedback.hidden = row.hidden || !row.querySelector('[aria-expanded=true]');
                }
            });
            table.hidden = !visible;
            var heading = table.previousElementSibling;
            if (heading && heading.matches('.batch-heading')) heading.hidden = !visible;
        });
    }

    function revealLinkedCase() {
        if (!/^#case-\d+$/.test(location.hash)) return;
        var row = document.getElementById(location.hash.slice(1));
        if (!row || !row.hidden) return;
        filterCases(false);
        row.focus({preventScroll: true});
        row.scrollIntoView({block: 'nearest'});
    }

    var filter = list.querySelector('#failed-only');
    if (filter) filter.hidden = false;
    window.addEventListener('hashchange', revealLinkedCase);
    list.addEventListener('click', function (event) {
        var toggle = event.target.closest('#failed-only');
        if (toggle) filterCases(toggle.getAttribute('aria-pressed') !== 'true');
        var button = event.target.closest('button[aria-expanded]');
        if (button) setExpanded(button, button.getAttribute('aria-expanded') !== 'true');
    });

    function showState(error) {
        var message = error ? panel.dataset.error : (pending ? panel.dataset.live : '');
        if (label.textContent !== message) label.textContent = message;
        retry.hidden = !error;
        label.classList.toggle('visually-hidden', !error);
        notice.classList.toggle('field-error', error);
    }

    function render(html) {
        var template = document.createElement('template');
        template.innerHTML = html;
        var summary = template.content.querySelector('.result-summary');
        var report = template.content.querySelector('#case-report');
        if (!summary || !report || summary.dataset.id !== panel.dataset.id ||
                !['0', '1'].includes(summary.dataset.graded) || !summary.querySelector('#verdict-title')) return false;
        var active = document.activeElement;
        var focused = active.closest('.result-summary, #case-report') ? active : null;
        var filtered = list.querySelector('#failed-only[aria-pressed=true]');
        var expanded = Array.from(list.querySelectorAll('[aria-expanded=true]'));
        var positions = Array.from(list.querySelectorAll('.h-scrollable-table'), function (table) {
            return table.scrollLeft;
        });
        var wasPending = pending;
        pending = summary.dataset.graded !== '1';
        var canAbort = pending && summary.dataset.canAbort === '1';
        var rejudge = list.querySelector('[data-rejudge]');
        var canRejudge = !pending && summary.dataset.canRejudge === '1';
        var returnFocus = active === retry || (abort && !canAbort && abort.contains(active)) ||
            (rejudge && !canRejudge && rejudge.contains(active));
        if (abort) abort.hidden = !canAbort;
        if (rejudge) rejudge.hidden = !canRejudge;
        // Source links and forms must keep focus and any in-flight state.
        list.querySelector('.result-summary').replaceWith(summary);
        list.querySelector('#case-report').replaceWith(report);
        expanded.forEach(function (old) {
            var button = document.getElementById(old.id);
            if (button) setExpanded(button, true);
        });
        if (filtered) filterCases(true);
        else if (report.querySelector('#failed-only')) report.querySelector('#failed-only').hidden = false;
        list.querySelectorAll('.h-scrollable-table').forEach(function (table, index) {
            table.scrollLeft = positions[index] || 0;
        });
        var title = document.getElementById('verdict-title');
        if (focused || returnFocus) {
            var target = focused && focused.id && document.getElementById(focused.id);
            if (target && target.closest('[hidden]')) target = report.querySelector('#failed-only');
            (target || title).focus({preventScroll: true});
        }
        showState(false);
        if (!pending && wasPending) label.textContent = title.textContent.trim();
        if (window.trackSubmission) window.trackSubmission(panel.dataset.id, pending);
        return true;
    }

    function schedule(delay) {
        clearTimeout(timer);
        if (!navigator.onLine || document.hidden) return;
        timer = setTimeout(refresh, delay);
    }

    function refresh() {
        if (loading || !navigator.onLine || document.hidden) return;
        loading = true;
        requested = false;
        retry.setAttribute('aria-disabled', 'true');
        $.ajax({
            url: panel.dataset.url,
            data: {id: panel.dataset.id},
            cache: false,
            timeout: 12000,
            dataType: 'text'
        }).done(function (html) {
            failures = render(html) ? 0 : failures + 1;
        }).fail(function () {
            ++failures;
        }).always(function () {
            loading = false;
            retry.removeAttribute('aria-disabled');
            if (failures) showState(true);
            if (requested) schedule(400);
            else if ((pending || failures) && failures < 5) {
                schedule(failures ? Math.min(30000, 2000 * Math.pow(2, failures)) : 3000);
            }
        });
    }

    function resume() {
        if (pending || requested || failures) schedule(0);
    }

    if (abort) {
        document.addEventListener('keydown', function (event) {
            if (abort.hidden || event.repeat || event.defaultPrevented || event.key !== 'Enter' ||
                !(event.ctrlKey || event.metaKey) || document.querySelector('dialog[open]') ||
                event.target.matches('input, textarea, select, button, a') || event.target.isContentEditable) return;
            event.preventDefault();
            abort.requestSubmit();
        });
    }

    retry.addEventListener('click', refresh);
    window.addEventListener('online', resume);
    window.addEventListener('pageshow', function (event) { if (event.persisted) resume(); });
    document.addEventListener('visibilitychange', resume);
    if (panel.dataset.channel && window.event_dispatcher) {
        window.event_dispatcher.on(panel.dataset.channel, function () {
            // Coalesce bursts of test results. Only the permission-checked page fragment is authoritative.
            if (requested) return;
            requested = true;
            schedule(250);
        });
        window.event_dispatcher.onwsclose(function () {
            if (pending) schedule(0);
        });
    }
    showState(false);
    if (pending) schedule(1500);
})();
