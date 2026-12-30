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
    const last = Number(input.dataset.last);
    const plain = code.classList.contains('reader-plain');
    const text = plain ? code.textContent : '';
    let current = 1;
    let position = '1';
    let selected = code.querySelector('a');
    let marker;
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
            input.value = position;
            input.focus();
            input.select();
        }
    }

    // Large files stay as text. Only the requested line needs its own element.
    function plainLine(number) {
        let start = 0;
        for (let line = 1; line < number; ++line) start = text.indexOf('\n', start) + 1;
        const end = text.indexOf('\n', start);
        return {start, content: text.slice(start, end === -1 ? text.length : end)};
    }

    function markPlainLine(number, line) {
        const target = document.createElement('span');
        target.tabIndex = 0;
        target.id = 'line-' + number;
        target.setAttribute('role', 'group');
        target.setAttribute('aria-label', lineLabel(number));
        target.textContent = line.content;
        code.replaceChildren(text.slice(0, line.start), target, text.slice(line.start + line.content.length));
        return target;
    }

    function lineLabel(number) {
        return label.dataset.position.replace('%(number)s', number);
    }

    function invalid(value, message) {
        openJump(true);
        input.value = value;
        input.setAttribute('aria-invalid', 'true');
        error.textContent = message;
        input.select();
    }

    // Keep syntax highlighting intact. An empty mark at end of line is a CSS caret,
    // so even a tab, an empty row or the last column copies exactly as submitted.
    function markColumn(line, offset) {
        const mark = document.createElement('mark');
        mark.className = 'reader-column';
        const walker = document.createTreeWalker(line, NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            if (offset < node.length) {
                const character = node.splitText(offset);
                character.splitText(character.data.codePointAt(0) > 0xffff ? 2 : 1);
                character.before(mark);
                mark.append(character);
                return mark;
            }
            offset -= node.length;
        }
        line.append(mark);
        return mark;
    }

    function reveal() {
        revealCodeLine(marker || selected, toolbar);
        if (!marker) return;
        const bounds = marker.getBoundingClientRect();
        const frame = viewport.getBoundingClientRect();
        const left = plain ? frame.left : selected.getBoundingClientRect().right;
        if (bounds.left < left + 4 || bounds.right > frame.right - 4) {
            viewport.scrollLeft += bounds.left - (left + frame.right - bounds.width) / 2;
        }
    }

    function selectLine(value, writeHash) {
        const parts = /^(\d+)(?::(\d+))?$/.exec(String(value).trim());
        const number = parts && Number(parts[1]);
        if (!number || number > last) return invalid(value, error.dataset.error);
        const line = plain ? plainLine(number) : code.children[number - 1].lastElementChild;
        let column = parts[2] && Number(parts[2]);
        if (parts[2]) {
            const content = plain ? line.content : line.textContent;
            if (!column || column > content.length + 1) {
                return invalid(value, error.dataset.column.replace('%(last)s', content.length + 1));
            }
            // A caret cannot split a surrogate pair.
            if (/[\uDC00-\uDFFF]/.test(content.charAt(column - 1))) --column;
        }
        openJump(false);
        if (marker) {
            const parent = marker.parentNode;
            marker.replaceWith(...marker.childNodes);
            parent.normalize();
            marker = null;
        }
        if (selected) {
            selected.tabIndex = -1;
            selected.removeAttribute('aria-current');
            selected.setAttribute('aria-label', lineLabel(current));
        }
        current = number;
        position = column ? number + ':' + column : String(number);
        const hash = '#line-' + position;
        selected = plain ? markPlainLine(number, line) : line.previousElementSibling;
        selected.tabIndex = 0;
        selected.setAttribute('aria-current', 'location');
        if (column) {
            marker = markColumn(plain ? selected : line, column - 1);
            selected.setAttribute('aria-label', label.dataset.column.replace('%(row)s', number)
                .replace('%(column)s', column));
        }
        share.dataset.copyLink = location.pathname + hash;
        if (resubmit) resubmit.hash = hash;
        label.textContent = lineLabel(position);
        total.hidden = !!column;
        if (writeHash) history.replaceState(history.state, '', hash);
        if (!marker) viewport.scrollLeft = 0;
        if (document.activeElement === selected) reveal();
        else selected.focus({preventScroll: true});
    }

    function followHash() {
        if (location.hash.startsWith('#line-')) {
            selectLine(location.hash.slice(6), false);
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
        selectLine(input.value, true);
    });
    input.addEventListener('input', clearError);
    wrap.addEventListener('click', function () {
        const bounds = (marker || selected).getBoundingClientRect();
        const visible = bounds.bottom > toolbar.getBoundingClientRect().bottom && bounds.top < innerHeight;
        wrapPreference = wrap.getAttribute('aria-pressed') !== 'true';
        updateWrap();
        if (visible) reveal();
    });
    narrow.addEventListener('change', updateWrap);
    window.addEventListener('resize', function () {
        if (document.activeElement === selected) requestAnimationFrame(reveal);
    });
    if (plain) selected = markPlainLine(1, plainLine(1));
    // Left and right still scroll the reader from the current line. Keep the
    // whole file in the Tab order only in the no-script version.
    viewport.tabIndex = -1;
    code.addEventListener('focusin', event => {
        if (event.target === selected) reveal();
        else revealCodeLine(event.target, toolbar);
    });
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
