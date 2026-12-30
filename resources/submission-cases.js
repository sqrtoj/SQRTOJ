// The report only contains cases and feedback the server allowed this reader to see.
function initSubmissionCases(list) {
    'use strict';
    const report = list.querySelector('#case-report');
    const toggle = report.querySelector('#failed-only');
    const count = report.querySelector('.case-count');
    const total = count?.textContent.trim();
    const jump = report.querySelector('#case-jump');
    const input = report.querySelector('#case-number');
    const error = report.querySelector('#case-error');
    const position = report.querySelector('#failure-position');
    const failureCount = position?.textContent;
    const failures = Array.from(report.querySelectorAll('.case-row[data-failed]'));
    let current = -1;
    let selected;
    let returnTo;
    let pendingState;

    function expand(button, open) {
        button.setAttribute('aria-expanded', String(open));
        document.getElementById(button.getAttribute('aria-controls')).hidden = !open;
    }

    const disclosure = report.querySelector('#case-disclosure');
    if (disclosure) {
        report.querySelectorAll('.case-feedback').forEach(function (feedback) {
            const heading = feedback.previousElementSibling.querySelector('th');
            const button = disclosure.content.firstElementChild.cloneNode(true);
            button.id = feedback.id.replace('feedback-', 'expand-');
            button.setAttribute('aria-controls', feedback.id);
            button.append(heading.textContent);
            heading.replaceChildren(button);
            feedback.hidden = true;
        });
    }

    function filterCases(enabled) {
        if (!toggle) return;
        toggle.setAttribute('aria-pressed', String(enabled));
        if (count) count.textContent = enabled ? count.dataset.filtered : total;
        report.querySelectorAll('.testcase-table-scroll').forEach(function (table) {
            let visible = false;
            table.querySelectorAll('.case-row').forEach(function (row) {
                row.hidden = enabled && !row.hasAttribute('data-failed');
                visible = visible || !row.hidden;
                const feedback = row.nextElementSibling;
                if (feedback?.matches('.case-feedback')) {
                    feedback.hidden = row.hidden || !row.querySelector('[aria-expanded=true]');
                }
            });
            table.hidden = !visible;
            const heading = table.previousElementSibling;
            if (heading?.matches('.batch-heading')) heading.hidden = !visible;
        });
    }

    function updatePosition(row) {
        selected?.removeAttribute('aria-current');
        selected = row;
        selected?.setAttribute('aria-current', 'location');
        current = failures.indexOf(row);
        if (position) position.textContent = current < 0 ? failureCount : (current + 1) + ' / ' + failures.length;
    }

    function linkedCase() {
        if (!/^#case-\d+$/.test(location.hash)) return null;
        return report.querySelector(location.hash);
    }

    // Chromium can skip scroll margins inside a horizontal scroller, leaving
    // the target behind the contest banner or the sticky filter.
    function keepVisible(target) {
        const rect = target.getBoundingClientRect();
        const padding = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
        const top = padding + parseFloat(getComputedStyle(target).scrollMarginTop);
        if (rect.top < top || rect.top >= innerHeight) window.scrollBy(0, Math.floor(rect.top - top));
        else if (rect.bottom > innerHeight && rect.height <= innerHeight - top) {
            window.scrollBy(0, Math.ceil(rect.bottom - innerHeight));
        }
    }

    function reveal() {
        const row = linkedCase();
        updatePosition(row);
        if (!row) return;
        if (row.hidden) filterCases(false);
        row.focus({preventScroll: true});
        keepVisible(row);
    }

    function visit(row, control) {
        returnTo = control;
        // Native fragment navigation can refocus the row after the user has already tabbed away.
        const hash = '#' + row.id;
        if (hash !== location.hash) {
            if (linkedCase()) history.replaceState(history.state, '', hash);
            else history.pushState(history.state, '', hash);
        }
        reveal();
    }

    function step(direction, control) {
        const last = failures.length - 1;
        const next = current < 0 ? (direction > 0 ? 0 : last) : (current + direction + failures.length) % failures.length;
        visit(failures[next], control);
    }

    function validate(invalid) {
        input.setAttribute('aria-invalid', String(invalid));
        error.textContent = invalid ? error.dataset.missing : '';
    }

    function findNumber() {
        const value = input.value.trim().replace(/^#/, '');
        return /^\d+$/.test(value) && report.querySelector('.case-row[data-number="' + Number(value) + '"]');
    }

    if (jump) {
        jump.hidden = false;
        jump.addEventListener('submit', function (event) {
            event.preventDefault();
            const row = findNumber();
            validate(!row);
            if (!row) return input.focus();
            visit(row, input);
        });
        input.addEventListener('input', function () { validate(false); });
        input.addEventListener('keydown', function (event) {
            if (event.key === 'Escape') {
                input.value = '';
                validate(false);
            }
        });
    }
    if (toggle) {
        toggle.hidden = false;
        toggle.addEventListener('click', function () { filterCases(toggle.getAttribute('aria-pressed') !== 'true'); });
    }
    const navigation = report.querySelector('.case-failures');
    if (navigation) navigation.hidden = false;
    report.querySelector('#previous-failure')?.addEventListener('click', function () { step(-1, this); });
    report.querySelector('#next-failure')?.addEventListener('click', function () { step(1, this); });
    report.addEventListener('click', function (event) {
        const button = event.target.closest('.case-row button[aria-expanded]');
        if (button) {
            updatePosition(button.closest('tr'));
            expand(button, button.getAttribute('aria-expanded') !== 'true');
        }
    });
    report.addEventListener('keydown', function (event) {
        if (event.key !== 'Escape' || event.defaultPrevented || !event.target.closest('table')) return;
        (returnTo || input || list.querySelector('#first-failure'))?.focus();
    });
    const first = list.querySelector('#first-failure');
    first?.addEventListener('click', function (event) {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        const row = report.querySelector(first.hash);
        if (!row) return;
        event.preventDefault();
        visit(row, first);
    });
    updatePosition(linkedCase());

    report.addEventListener('focusin', function ({target}) {
        if (!target.closest('.testcase-table-scroll')) return;
        requestAnimationFrame(function () {
            if (target === document.activeElement && target.matches(':focus-visible')) keepVisible(target);
        });
    });

    // Set the initial inset before the browser follows a deep link.
    const tools = report.querySelector('.case-tools');
    function measureTools() {
        const height = tools.offsetHeight;
        tools.classList.toggle('is-sticky', height <= 128);
        report.style.setProperty('--case-tools-height', height + 'px');
    }
    const resize = jump && window.ResizeObserver && new ResizeObserver(measureTools);
    if (resize) {
        if (linkedCase()) measureTools();
        resize.observe(tools);
    }

    function save() {
        if (resize) resize.disconnect();
        // The judge replaces database rows on a rejudge. Only printed numbers
        // are stable, and a grading update may contain just the first batch.
        const expanded = pendingState?.expanded || new Set();
        report.querySelectorAll('.case-row button[aria-expanded]').forEach(function (button) {
            const number = button.closest('tr').dataset.number;
            if (button.getAttribute('aria-expanded') === 'true') expanded.add(number);
            else expanded.delete(number);
        });
        const linked = linkedCase();
        const link = linked ? {hash: location.hash, number: linked.dataset.number} : pendingState?.link;
        const scroll = pendingState?.scroll || [];
        report.querySelectorAll('.testcase-table-scroll').forEach(function (table, index) {
            scroll[index] = table.scrollLeft;
        });
        return {
            value: input?.value ?? pendingState?.value,
            invalid: input ? input.getAttribute('aria-invalid') === 'true' : pendingState?.invalid,
            filtered: toggle ? toggle.getAttribute('aria-pressed') === 'true' : pendingState?.filtered,
            expanded, scroll, link,
            returnId: returnTo?.id ?? pendingState?.returnId,
            currentNumber: failures[current]?.dataset.number ?? pendingState?.currentNumber,
        };
    }

    function replacementId(focused, rows) {
        const old = focused?.closest('.case-row') || focused?.closest('.case-feedback')?.previousElementSibling;
        if (!old) return focused?.id;
        const replacement = rows.get(old.dataset.number);
        // Case rows, their disclosures and their copy buttons share the row's numeric suffix.
        return replacement && focused.id.replace(/\d+$/, replacement.id.slice('case-'.length));
    }

    function restore(state, pending, focused) {
        if (!report.dataset.access.startsWith('cases')) return focused?.id;
        if (pending) pendingState = state;
        const rows = new Map();
        report.querySelectorAll('.case-row').forEach(function (row) {
            rows.set(row.dataset.number, row);
        });
        const linked = rows.get(state.link?.number);
        if (linked && state.link.hash === location.hash && location.hash !== '#' + linked.id) {
            history.replaceState(history.state, '', '#' + linked.id);
            updatePosition(linked);
        }
        if (input && state.value !== undefined) {
            input.value = state.value;
            validate(state.invalid && !findNumber());
        }
        returnTo = state.returnId && document.getElementById(state.returnId);
        if (state.currentNumber) updatePosition(rows.get(state.currentNumber));
        state.expanded.forEach(function (number) {
            const button = rows.get(number)?.querySelector('button[aria-expanded]');
            if (button) expand(button, true);
        });
        if (state.filtered) filterCases(true);
        report.querySelectorAll('.testcase-table-scroll').forEach(function (table, index) {
            table.scrollLeft = state.scroll[index] || 0;
        });
        return replacementId(focused, rows);
    }

    return {reveal, save, restore};
}
