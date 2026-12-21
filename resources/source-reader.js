(function () {
    'use strict';

    const code = document.getElementById('source-text');
    const viewport = code.parentElement;
    const jump = document.getElementById('reader-jump');
    const label = jump.querySelector('[data-position]');
    const total = jump.querySelector('[data-total]');
    const share = document.getElementById('reader-link');
    const form = document.getElementById('reader-location');
    const toolbar = form.parentElement;
    const input = document.getElementById('reader-line');
    const error = document.getElementById('reader-error');
    const wrap = document.getElementById('reader-wrap');
    const resubmit = document.querySelector('[data-resubmit]');
    const narrow = window.matchMedia('(max-width: 640px)');
    const last = Number(input.max);
    const plain = code.classList.contains('reader-plain');
    const text = plain ? code.textContent : '';
    let current = 1;
    let selected = code.querySelector('a');
    let wrapPreference;

    function updateWrap() {
        const wrapped = wrapPreference ?? narrow.matches;
        wrap.setAttribute('aria-pressed', String(wrapped));
        viewport.classList.toggle('reader-wrapped', wrapped);
        if (wrapped) viewport.scrollLeft = 0;
    }

    function clearError() {
        input.removeAttribute('aria-invalid');
        error.textContent = '';
    }

    function openJump(open) {
        clearError();
        form.hidden = !open;
        jump.setAttribute('aria-expanded', String(open));
        if (open) {
            input.value = current;
            input.focus();
            input.select();
        }
    }

    // Large files stay as text. Only the requested line needs its own element.
    function markPlainLine(number) {
        let start = 0;
        for (let line = 1; line < number; ++line) start = text.indexOf('\n', start) + 1;
        const end = text.indexOf('\n', start);
        const target = document.createElement('span');
        target.tabIndex = 0;
        target.id = 'line-' + number;
        target.setAttribute('role', 'group');
        target.setAttribute('aria-label', label.dataset.position.replace('%(number)s', number));
        target.textContent = text.slice(start, end === -1 ? text.length : end);
        code.replaceChildren(text.slice(0, start), target, end === -1 ? '' : text.slice(end));
        return target;
    }

    function selectLine(number, writeHash) {
        if (!Number.isInteger(number) || number < 1 || number > last) {
            const value = input.value;
            openJump(true);
            input.value = writeHash ? value : (Number.isFinite(number) ? number : '');
            input.setAttribute('aria-invalid', 'true');
            error.textContent = error.dataset.error;
            input.select();
            return;
        }
        openJump(false);
        if (selected) {
            selected.tabIndex = -1;
            selected.removeAttribute('aria-current');
        }
        current = number;
        const hash = '#line-' + number;
        selected = plain ? markPlainLine(number) : code.children[number - 1].firstElementChild;
        selected.tabIndex = 0;
        selected.setAttribute('aria-current', 'location');
        share.dataset.copyLink = hash;
        if (resubmit) resubmit.hash = hash;
        label.textContent = label.dataset.position.replace('%(number)s', number);
        total.hidden = false;
        if (writeHash) history.replaceState(history.state, '', hash);
        if (plain) viewport.scrollLeft = 0;
        if (document.activeElement === selected) revealCodeLine(selected, toolbar);
        else selected.focus({preventScroll: true});
    }

    function followHash() {
        if (location.hash.startsWith('#line-')) {
            const value = location.hash.slice(6);
            selectLine(/^\d+$/.test(value) ? Number(value) : NaN, false);
        }
    }

    code.addEventListener('click', function (event) {
        const link = event.target.closest('a[data-number]');
        if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        selectLine(Number(link.dataset.number), true);
    });
    code.addEventListener('keydown', function (event) {
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.isComposing) return;
        const line = {Home: 1, End: last, ArrowUp: current - 1, ArrowDown: current + 1}[event.key];
        if (line === undefined) return;
        event.preventDefault();
        if (line >= 1 && line <= last) selectLine(line, true);
    });
    jump.addEventListener('click', () => openJump(form.hidden));
    function closeJump() {
        openJump(false);
        jump.focus();
    }
    form.querySelector('[data-close]').addEventListener('click', closeJump);
    form.addEventListener('keydown', function (event) {
        if (event.key !== 'Escape' || event.isComposing) return;
        event.preventDefault();
        closeJump();
    });
    form.addEventListener('submit', function (event) {
        event.preventDefault();
        selectLine(/^\d+$/.test(input.value) ? input.valueAsNumber : NaN, true);
    });
    input.addEventListener('input', clearError);
    wrap.addEventListener('click', function () {
        const bounds = selected.getBoundingClientRect();
        const visible = bounds.bottom > toolbar.getBoundingClientRect().bottom && bounds.top < innerHeight;
        wrapPreference = wrap.getAttribute('aria-pressed') !== 'true';
        updateWrap();
        if (visible) revealCodeLine(selected, toolbar);
    });
    narrow.addEventListener('change', updateWrap);
    window.addEventListener('resize', function () {
        if (document.activeElement === selected) requestAnimationFrame(() => revealCodeLine(selected, toolbar));
    });
    if (plain) selected = markPlainLine(1);
    // Left and right still scroll the reader from the current line. Keep the
    // whole file in the Tab order only in the no-script version.
    viewport.tabIndex = -1;
    code.addEventListener('focusin', event => revealCodeLine(event.target, toolbar));
    jump.hidden = wrap.hidden = false;
    const count = document.querySelector('.reader-count');
    label.textContent = count.textContent;
    count.hidden = true;
    updateWrap();
    window.addEventListener('hashchange', followHash);
    window.addEventListener('pageshow', event => {
        if (!event.persisted) requestAnimationFrame(followHash);
    });
})();
