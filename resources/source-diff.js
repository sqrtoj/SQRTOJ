(function () {
    'use strict';

    const panel = document.getElementById('source-diff');
    const data = document.getElementById('diff-data');
    const summary = document.querySelector('.diff-summary');
    const toggle = summary.querySelector('button');
    const message = panel.querySelector('[role="status"]');
    const retry = panel.querySelector('[data-retry-diff]');
    const files = Array.from(document.querySelectorAll('.diff-sources [data-source-url]'));
    const navigation = panel.querySelector('[data-change-nav]');
    const [previous, following] = navigation.querySelectorAll('button');
    const position = navigation.querySelector('output');
    const failure = message.textContent;
    const scroll = panel.querySelector('.diff-scroll');
    const table = document.getElementById('diff-lines');
    const earlier = document.getElementById('diff-earlier');
    const more = document.getElementById('diff-more');
    const wide = window.matchMedia('(min-width: 960px)');
    const pageSize = 240;
    const body = table.tBodies[0];
    let worker, timer, result, rows, next, split, firstAddition;
    let readingPoint, frame, renderedWide, lineLink;
    let selectedChange = 0;
    let start = 0;
    let end = 0;

    function stop() {
        clearTimeout(timer);
        if (worker) {
            worker.onmessage = worker.onerror = worker.onmessageerror = null;
            worker.terminate();
            worker = null;
        }
        retry.removeAttribute('aria-disabled');
        panel.removeAttribute('aria-busy');
    }

    function unavailable() {
        stop();
        message.textContent = failure;
        message.hidden = false;
        retry.hidden = false;
    }

    function cell(row, text, className, tag = 'td') {
        const item = document.createElement(tag);
        item.className = className;
        item.textContent = text;
        row.appendChild(item);
        return item;
    }

    function code(row, line) {
        if (!line) {
            cell(row, '', 'diff-blank').colSpan = 2;
            return;
        }
        const type = line.sign === '+' ? 'diff-add' : line.sign === '-' ? 'diff-remove' : '';
        cell(row, line.sign, 'diff-sign ' + type);
        // Source and patch metadata must never become markup.
        const content = cell(row, line.text, 'diff-code ' + type);
        if (line.noNewline) {
            const end = document.createElement('span');
            end.className = 'diff-note';
            end.textContent = '↵';
            end.title = panel.dataset.eof;
            end.setAttribute('role', 'img');
            end.setAttribute('aria-label', panel.dataset.eof);
            content.appendChild(end);
        }
    }

    function lineNumber(row, line, side) {
        const number = cell(row, '', 'diff-number');
        if (!line) return;
        const link = document.createElement('a');
        link.href = files[side].href + '#line-' + line.number;
        link.textContent = line.number;
        link.dataset.side = side;
        link.title = files[side].title + ' · ' + panel.dataset.line.replace('%(number)s', line.number);
        link.setAttribute('aria-label', link.title);
        link.tabIndex = lineLink ? -1 : 0;
        if (!lineLink) lineLink = link;
        number.appendChild(link);
    }

    function lineRow(before, after, split, change) {
        const row = document.createElement('tr');
        if (change !== undefined) row.dataset.change = change;
        lineNumber(row, before, 0);
        if (split) code(row, before);
        lineNumber(row, after, 1);
        code(row, split ? after : after || before);
        return row;
    }

    function sourceLine(lines, index, first, side, sign) {
        if (index >= lines.length) return null;
        const number = first + index;
        return {number, sign, text: lines[index], noNewline: result.ends[side] === number};
    }

    // A logical pair occupies one split row or up to two unified rows.
    // Skip whole blocks before the requested change without creating DOM nodes.
    function* linePairs() {
        let change = -1;
        for (const block of result.blocks) {
            if (block.range) {
                if (block.start >= start) yield block;
                continue;
            }
            const {before, after, changed, oldLine, newLine} = block;
            if (changed) change++;
            const length = Math.max(before.length, after.length);
            for (let i = Math.max(0, start - block.start); i < length; ++i) {
                yield {
                    change: changed ? change : undefined,
                    before: sourceLine(before, i, oldLine, 0, changed ? '-' : ' '),
                    after: sourceLine(changed ? after : before, i, newLine, 1, changed ? '+' : ' '),
                };
            }
        }
    }

    function appendPair(fragment, {before, after, range, change}) {
        let row;
        if (range) {
            row = document.createElement('tr');
            cell(row, range, 'diff-range').colSpan = split ? 6 : 4;
        } else if (!split && (before?.sign === '-' || after?.sign === '+')) {
            // Keep all removals before additions, even across page boundaries.
            if (before) {
                row = lineRow(before, null, false, change);
                (firstAddition?.parentNode || fragment).insertBefore(row, firstAddition);
            }
            if (after) {
                const addition = lineRow(null, after, false, change);
                addition.dataset.pair = end;
                addition.dataset.addition = '';
                fragment.appendChild(addition);
                if (!firstAddition) firstAddition = addition;
                if (!row) row = addition;
            }
            return row;
        } else {
            row = lineRow(before, after, split, change);
        }
        firstAddition = null;
        fragment.appendChild(row);
        return row;
    }

    function focusRow(row) {
        row.tabIndex = -1;
        row.focus({preventScroll: true});
    }

    function updateNavigation() {
        const {changes} = result;
        navigation.hidden = changes.length < 2;
        if (navigation.hidden) return;
        position.textContent = position.dataset.format.replace('%(current)s', selectedChange + 1)
            .replace('%(total)s', changes.length);
        previous.setAttribute('aria-disabled', String(!selectedChange));
        following.setAttribute('aria-disabled', String(selectedChange === changes.length - 1));
        body.querySelector('[data-current]')?.removeAttribute('data-current');
        // A page of earlier context can begin midway through a long replacement.
        body.querySelector('tr[data-change="' + selectedChange + '"]')?.setAttribute('data-current', '');
    }

    function moveChange(step) {
        const pair = result.changes[selectedChange + step];
        if (pair === undefined) return;
        selectedChange += step;
        if (pair < start || pair >= end) {
            // Start a bounded page at this edit, including its preceding context.
            renderRows(Math.max(0, pair - 4));
        } else {
            updateNavigation();
        }
        const target = findRow({pair});
        setLineLink(target.querySelector('a'));
        revealCodeLine(target, navigation);
    }
    previous.addEventListener('click', () => moveChange(-1));
    following.addEventListener('click', () => moveChange(1));

    // Line links occupy one Tab stop, regardless of the number of loaded pages.
    function setLineLink(link) {
        if (lineLink) lineLink.tabIndex = -1;
        lineLink = link;
        lineLink.tabIndex = 0;
    }
    body.addEventListener('focusin', event => {
        if (!event.target.matches('a[data-side]')) return;
        setLineLink(event.target);
        const change = event.target.closest('tr').dataset.change;
        if (change !== undefined && Number(change) !== selectedChange) {
            selectedChange = Number(change);
            updateNavigation();
        }
        revealCodeLine(event.target, navigation);
    });
    body.addEventListener('keydown', event => {
        if (!event.target.matches('a[data-side]') || event.altKey || event.ctrlKey ||
            event.metaKey || event.shiftKey || event.isComposing) return;
        const row = event.target.closest('tr');
        const side = event.target.dataset.side;
        let target;
        if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
            target = row.querySelector(event.key === 'ArrowLeft' ? '[data-side="0"]' : '[data-side="1"]');
        } else if (['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) {
            const direction = event.key === 'ArrowUp' || event.key === 'End' ? -1 : 1;
            let i = row.sectionRowIndex + direction;
            if (event.key === 'Home') i = 0;
            if (event.key === 'End') i = body.rows.length - 1;
            while (body.rows[i] && !target) {
                target = body.rows[i].querySelector('[data-side="' + side + '"]') || body.rows[i].querySelector('a');
                i += direction;
            }
        } else return;
        event.preventDefault();
        if (target) target.focus({preventScroll: true});
    });

    function appendPage(focus, extent = 0) {
        const fragment = document.createDocumentFragment();
        let first;
        let remaining = pageSize;
        while (!next.done && (extent ? end < extent : remaining > 0)) {
            const {before, after} = next.value;
            const cost = !split && before?.sign === '-' && after ? 2 : 1;
            if (!extent && cost > remaining) break;
            remaining -= cost;
            const row = appendPair(fragment, next.value);
            row.dataset.pair = end++;
            if (!first) first = row;
            next = rows.next();
        }
        body.appendChild(fragment);
        updateNavigation();
        earlier.hidden = start === 0;
        more.hidden = next.done;
        if (focus && first) focusPage(first);
    }

    function focusPage(row) {
        const link = row.querySelector('a') || row.nextElementSibling?.querySelector('a');
        if (link) link.focus({preventScroll: true});
        else {
            focusRow(row);
            revealCodeLine(row, navigation);
        }
    }

    function renderRows(from, extent) {
        body.replaceChildren();
        start = end = from;
        lineLink = firstAddition = null;
        rows = linePairs();
        next = rows.next();
        appendPage(false, extent);
    }

    function anchor(element) {
        const row = element?.closest('tr');
        if (!row || !body.contains(row)) return null;
        const side = element.dataset.side;
        return {pair: row.dataset.pair, side, addition: side === '1' || row.hasAttribute('data-addition')};
    }

    function findRow(point) {
        if (!point) return null;
        const selector = 'tr[data-pair="' + point.pair + '"]';
        if (!split && point.addition) {
            return body.querySelector(selector + '[data-addition]') || body.querySelector(selector);
        }
        return body.querySelector(selector);
    }

    function rememberPosition() {
        frame = null;
        if (wide.matches !== renderedWide) return;
        const row = document.elementFromPoint(innerWidth / 2, innerHeight / 2)?.closest('tr');
        readingPoint = scrollY > 0 ? anchor(row) : null;
        if (readingPoint) readingPoint.offset = row.getBoundingClientRect().top - innerHeight / 2;
    }

    function showDiff() {
        const focused = anchor(document.activeElement);
        const lastLink = anchor(lineLink);
        const lostControl = !wide.matches && document.activeElement === toggle;
        renderedWide = wide.matches;
        split = renderedWide && toggle.getAttribute('aria-pressed') === 'true';
        toggle.hidden = !renderedWide;
        table.classList.toggle('diff-split', split);
        const group = table.querySelector('colgroup');
        const sides = ['diff-number', 'diff-sign', 'diff-code'];
        const widths = split ? sides.concat(sides) : ['diff-number', ...sides];
        group.replaceChildren();
        for (const name of widths) {
            const col = document.createElement('col');
            col.className = name;
            group.appendChild(col);
        }
        table.tHead.replaceChildren();
        const header = table.tHead.insertRow();
        const {first, second, code} = panel.dataset;
        const columns = split ? [[first, 3], [second, 3]] : [[first, 1], [second, 1], [code, 2]];
        for (const [label, span] of columns) {
            const column = cell(header, label, '', 'th');
            column.colSpan = span;
            column.scope = 'col';
        }
        renderRows(start, end);
        if (lastLink) {
            const link = findRow(lastLink)?.querySelector('[data-side="' + lastLink.side + '"]');
            if (link) setLineLink(link);
        }
        const target = findRow(focused);
        if (target || lostControl) {
            if (lostControl || focused.side) lineLink.focus({preventScroll: true});
            else focusRow(target);
            revealCodeLine(document.activeElement, navigation);
        } else {
            const position = findRow(readingPoint);
            if (position) {
                window.scrollBy(0, position.getBoundingClientRect().top - innerHeight / 2 - readingPoint.offset);
            }
        }
        rememberPosition();
    }

    function showResult(event) {
        stop();
        result = event.data;
        if (!Array.isArray(result?.blocks) || !result.blocks.length || !Array.isArray(result.changes) ||
            !result.changes.length || !Array.isArray(result.ends) || !Number.isInteger(result.size)) {
            return unavailable();
        }
        const last = result.blocks[result.blocks.length - 1];
        const lineDigits = String(Math.max(last.oldLine + last.before.length,
            last.newLine + (last.changed ? last.after : last.before).length)).length;
        const idDigits = Math.max(panel.dataset.first.length, panel.dataset.second.length);
        table.style.setProperty('--number-width', 'max(var(--target), ' + Math.max(lineDigits + 2, idDigits + 1) + 'ch)');
        summary.querySelector('.diff-add b').textContent = '+' + event.data.added;
        summary.querySelector('.diff-remove b').textContent = '−' + event.data.removed;
        message.hidden = true;
        scroll.hidden = summary.hidden = false;
        showDiff();
        data.textContent = '';
        data.remove();
        if (document.activeElement === retry) focusPage(body.rows[0]);
        retry.hidden = true;
        earlier.addEventListener('click', function () {
            renderRows(Math.max(0, start - (split ? pageSize : pageSize / 2)), end);
            focusPage(body.rows[0]);
        });
        more.addEventListener('click', () => appendPage(true));
        toggle.addEventListener('click', function () {
            toggle.setAttribute('aria-pressed', String(toggle.getAttribute('aria-pressed') !== 'true'));
            showDiff();
        });
        wide.addEventListener('change', showDiff);
        window.addEventListener('resize', function () {
            if (body.contains(document.activeElement)) revealCodeLine(document.activeElement, navigation);
        });
        window.addEventListener('scroll', () => {
            if (!frame) frame = requestAnimationFrame(rememberPosition);
        }, {passive: true});
    }

    function compare() {
        if (worker) return;
        message.textContent = panel.dataset.loading;
        panel.setAttribute('aria-busy', 'true');
        retry.setAttribute('aria-disabled', 'true');
        try {
            worker = new Worker(panel.dataset.worker);
            worker.onmessage = function (event) {
                if (event.currentTarget !== worker) return;
                try {
                    showResult(event);
                } catch (error) {
                    scroll.hidden = summary.hidden = navigation.hidden = earlier.hidden = more.hidden = true;
                    unavailable();
                }
            };
            worker.onmessageerror = unavailable;
            worker.onerror = function (event) {
                event.preventDefault();
                unavailable();
            };
            timer = setTimeout(unavailable, 8000);
            worker.postMessage({
                library: new URL(panel.dataset.library, document.baseURI).href,
                sources: JSON.parse(data.textContent),
            });
        } catch (error) {
            unavailable();
        }
    }
    retry.addEventListener('click', compare);
    compare();
})();
