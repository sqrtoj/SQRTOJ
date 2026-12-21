(function () {
    'use strict';
    // Leave server-rendered feedback and the native refresh form usable on a partial load.
    if (typeof initSubmissionCases !== 'function') return;
    const panel = document.querySelector('.judging-status');
    const list = panel.querySelector('#test-cases');
    const abort = panel.querySelector('#abort-button');
    const rejudge = list.querySelector('[data-rejudge]');
    const resubmit = list.querySelector('[data-resubmit]');
    const viewer = list.querySelector('.result-summary').dataset.viewer;
    const notice = panel.querySelector('.judging-notice');
    const label = notice.querySelector('[role=status]');
    const retry = notice.querySelector('button');
    const reload = notice.querySelector('a');
    let cases = initSubmissionCases(list);
    let pending = list.querySelector('.result-summary').dataset.graded !== '1';
    let timer;
    let request;
    let requested = false;
    let failures = 0;
    let waiting = false;
    let inactive = false;
    let lostAccess = false;
    let verdict = '';

    window.addEventListener('hashchange', function () { cases?.reveal(); });
    if (location.hash) cases.reveal();

    function showState() {
        const online = navigator.onLine;
        let message = verdict;
        if (lostAccess) message = panel.dataset.changed;
        else if (online && waiting) message = panel.dataset.waiting;
        else if (online && request && document.activeElement === retry) message = panel.dataset.loading;
        else if (online && failures) message = panel.dataset.error;
        else if (online && pending) message = panel.dataset.live;
        if (label.textContent !== message) label.textContent = message;
        retry.hidden = lostAccess || !(pending || failures);
        retry.setAttribute('aria-disabled', String(!online || !!request || waiting));
        label.classList.toggle('visually-hidden', !(lostAccess || (online && (waiting || failures))));
        notice.classList.toggle('field-error', lostAccess || (online && failures > 0));
        if (reload) reload.hidden = !lostAccess;
    }

    function clearReport() {
        const focused = panel.contains(document.activeElement);
        lostAccess = true;
        waiting = false;
        cases.save();
        cases = null;
        list.replaceChildren();
        if (abort) abort.remove();
        window.trackSubmission?.(panel.dataset.id, false);
        showState();
        if (focused) reload?.focus();
    }

    function restoreFocus(focused, id, title) {
        const target = id && document.getElementById(id);
        if (!target || target.closest('[hidden]') ||
                (focused.matches('.compiler-issues a') && target.href !== focused.href)) {
            (document.querySelector('#failed-only:not([hidden])') || title).focus();
            return;
        }
        target.focus({preventScroll: true});
        if (target instanceof HTMLInputElement) {
            target.setSelectionRange(focused.selectionStart, focused.selectionEnd, focused.selectionDirection);
        }
    }

    function updateActions(summary) {
        const graded = summary.dataset.graded === '1';
        const active = document.activeElement;
        const canAbort = !graded && summary.dataset.canAbort === '1';
        const canRejudge = graded && summary.dataset.canRejudge === '1';
        const canResubmit = summary.dataset.canResubmit === '1';
        const moved = (!canAbort && abort?.contains(active)) || (!canRejudge && rejudge?.contains(active)) ||
            (!canResubmit && resubmit?.contains(active));
        if (abort) abort.hidden = !canAbort;
        if (rejudge) rejudge.hidden = !canRejudge;
        if (resubmit) resubmit.hidden = !canResubmit;
        return moved;
    }

    function render(summary, report, returnFocus) {
        const active = document.activeElement;
        const focused = active.closest('.result-summary, #case-report') ? active : null;
        const state = cases.save();
        const wasPending = pending;
        pending = summary.dataset.graded !== '1';
        // Keep the source links and forms intact, including in-flight actions.
        const previous = list.querySelector('.result-summary');
        const log = summary.querySelector('#compiler-log');
        const oldLog = previous.querySelector('#compiler-log');
        const output = summary.querySelector('#compiler-output');
        const oldOutput = previous.querySelector('#compiler-output');
        const sameOutput = output && oldOutput && output.textContent === oldOutput.textContent;
        if (log && oldLog && sameOutput) log.open = oldLog.open;
        const scroll = sameOutput && oldOutput.scrollLeft;
        previous.replaceWith(summary);
        if (scroll) output.scrollLeft = scroll;
        if (output) window.registerScrollRegions?.(summary);
        list.querySelector('#case-report').replaceWith(report);
        cases = initSubmissionCases(list);
        const focusId = cases.restore(state, pending, focused);
        window.bindCopyTargets?.(summary);
        window.bindCopyTargets?.(report);
        const title = summary.querySelector('#verdict-title');
        if (returnFocus || (active === retry && !pending)) title.focus();
        else if (focused && focused === oldOutput && !sameOutput) title.focus();
        else if (focused) restoreFocus(focused, focusId, title);
        if (pending) verdict = '';
        else if (wasPending || verdict) verdict = title.textContent.trim();
        window.trackSubmission?.(panel.dataset.id, pending);
    }

    function receive(html) {
        const template = document.createElement('template');
        template.innerHTML = html;
        const [summary, report, extra] = template.content.children;
        if (extra || !summary?.matches('section.result-summary') || !report?.matches('#case-report') ||
                !report.dataset.access || !summary.dataset.viewer ||
                summary.dataset.id !== panel.dataset.id || !['0', '1'].includes(summary.dataset.graded) ||
                !summary.querySelector('#verdict-title')) {
            ++failures;
            return;
        }
        if (summary.dataset.viewer !== viewer) return clearReport();
        failures = 0;
        // Defer replacing a selection, but never retain a report after an access change.
        const previous = list.querySelector('#case-report');
        const previousSummary = list.querySelector('.result-summary');
        waiting = previous.dataset.access === report.dataset.access &&
            previousSummary.dataset.canResubmit === summary.dataset.canResubmit && hasSelection();
        const returnFocus = updateActions(summary);
        if (!waiting) render(summary, report, returnFocus);
        else if (returnFocus) list.querySelector('#verdict-title').focus();
    }

    function available() {
        return !lostAccess && !inactive && navigator.onLine && !document.hidden;
    }

    function schedule(delay) {
        clearTimeout(timer);
        if (available() && (!waiting || requested) && !request) timer = setTimeout(refresh, delay);
    }

    function hasSelection() {
        const selection = window.getSelection();
        if (!selection?.rangeCount || selection.isCollapsed) return false;
        const range = selection.getRangeAt(0);
        return range.intersectsNode(list.querySelector('.result-summary')) ||
            range.intersectsNode(list.querySelector('#case-report'));
    }

    function refresh() {
        if (request || !available()) return;
        clearTimeout(timer);
        requested = false;
        const current = $.ajax({
            url: panel.dataset.url,
            data: {id: panel.dataset.id},
            cache: false,
            timeout: 12000,
            dataType: 'text'
        });
        request = current;
        showState();
        current.done(function (html) {
            if (request !== current) return;
            receive(html);
        }).fail(function (response) {
            if (request !== current) return;
            if ([401, 403, 404, 410].includes(response.status)) clearReport();
            else ++failures;
        }).always(function () {
            if (request !== current) return;
            request = null;
            if (lostAccess) return;
            showState();
            if (requested) schedule(400);
            else if ((pending || failures) && failures < 5) {
                schedule(failures ? Math.min(30000, 2000 * Math.pow(2, failures)) : 3000);
            }
        });
    }

    function interrupt() {
        clearTimeout(timer);
        if (request) {
            const old = request;
            request = null;
            requested = true;
            old.abort();
        }
        showState();
    }

    function resume() {
        if (lostAccess) return;
        if (waiting && !hasSelection()) {
            waiting = false;
            requested = true;
        }
        showState();
        if (pending || requested || failures) schedule(0);
    }

    if (abort) {
        document.addEventListener('keydown', function (event) {
            if (lostAccess || abort.hidden || event.repeat || event.defaultPrevented || event.key !== 'Enter' ||
                !(event.ctrlKey || event.metaKey) || document.querySelector('dialog[open]') ||
                event.target.matches('input, textarea, select, button, a') || event.target.isContentEditable) return;
            event.preventDefault();
            abort.requestSubmit();
        });
    }

    retry.form.addEventListener('submit', function (event) {
        event.preventDefault();
        if (!waiting) refresh();
    });
    document.addEventListener('selectionchange', function () { if (waiting && !hasSelection()) resume(); });
    window.addEventListener('offline', interrupt);
    window.addEventListener('online', resume);
    window.addEventListener('pagehide', function () { inactive = true; interrupt(); });
    window.addEventListener('pageshow', function (event) {
        if (!event.persisted) return;
        inactive = false;
        requested = true;
        resume();
    });
    document.addEventListener('visibilitychange', function () { if (document.hidden) interrupt(); else resume(); });
    if (panel.dataset.channel && window.event_dispatcher) {
        window.event_dispatcher.on(panel.dataset.channel, function () {
            if (requested || lostAccess) return;
            requested = true;
            schedule(250);
        });
        let disconnected = false;
        window.event_dispatcher.auto_reconnect = true;
        window.event_dispatcher.onconnectionchange(function (connected) {
            if (connected && disconnected) {
                requested = true;
                schedule(0);
            }
            disconnected = !connected;
        });
    }
    showState();
    if (pending) schedule(1500);
})();
