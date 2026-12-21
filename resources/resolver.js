(function () {
    'use strict';

    const main = document.getElementById('resolver');
    const labels = main.dataset;
    const board = main.querySelector('.scores');
    const table = board.querySelector('table');
    const header = table.tHead.rows[0];
    const body = table.tBodies[0];
    const presentation = main.querySelector('.presentation');
    const stage = document.getElementById('stage');
    const initialStage = stage.textContent;
    const status = document.getElementById('status');
    const counter = document.getElementById('counter');
    const cue = document.getElementById('up-next');
    const announcement = document.getElementById('last-result');
    const progress = main.querySelector('progress');
    const next = document.getElementById('next');
    const previous = document.getElementById('previous');
    const restart = document.getElementById('restart');
    const auto = document.getElementById('auto');
    const retry = document.getElementById('retry');
    const reload = document.getElementById('reload');
    const legend = main.querySelector('.legend');
    const revealed = [];
    const leaders = [];
    let data;
    let points;
    let results;
    let entries;
    let current;
    let playing = false;
    let timer;
    let request;

    const element = (tag, className, content) => {
        const node = document.createElement(tag);
        if (tag === 'td') node.setAttribute('role', 'cell');
        if (tag === 'tr') node.setAttribute('role', 'row');
        if (className) node.className = className;
        if (content !== undefined) node.textContent = content;
        return node;
    };

    function setMessage(text, recovery) {
        status.textContent = text;
        status.parentNode.classList.toggle('error', Boolean(recovery));
        retry.hidden = recovery !== 'retry';
        reload.hidden = recovery !== 'reload';
        if (recovery === 'reload') {
            if (next === document.activeElement || auto === document.activeElement) reload.focus();
            next.disabled = auto.disabled = true;
        }
    }

    function setScrollable() {
        if (!board.hidden && !board.hasAttribute('aria-hidden') &&
            (board.scrollWidth > board.clientWidth || board.scrollHeight > board.clientHeight)) board.tabIndex = 0;
        else board.removeAttribute('tabindex');
    }

    function placeholder() {
        board.hidden = false;
        board.setAttribute('aria-hidden', 'true');
        for (let i = 0; i < 5; i++) {
            const row = body.insertRow();
            for (const column of header.cells) row.insertCell().className = column.className + ' skeleton';
        }
    }

    function validCell(cell, final) {
        if (cell === null) return true;
        if (!cell || !Number.isFinite(cell.points)) return false;
        if (cell.pending) {
            return !final && cell.pending === true &&
                [cell.first, cell.time, cell.tries, cell.penalty].every(value => value === undefined);
        }
        return typeof cell.first === 'boolean' && (!cell.points || Number.isInteger(cell.time)) &&
            [cell.time, cell.tries, cell.penalty].every(value => value === undefined || Number.isInteger(value));
    }

    function validStanding(standing, count, final) {
        return standing && [standing.points, standing.penalty, standing.tie].every(Number.isFinite) &&
            Array.isArray(standing.cells) && standing.cells.length === count &&
            standing.cells.every(cell => validCell(cell, final));
    }

    function validStandings(value) {
        return value && ['icpc', 'vnoj'].includes(value.format) && Number.isInteger(value.precision) &&
            value.precision >= 0 && value.precision <= 10 && Array.isArray(value.problems) &&
            value.problems.every(problem => problem && typeof problem.label === 'string' && Number.isFinite(problem.points)) &&
            Array.isArray(value.rows) && value.rows.every(row => row && typeof row.name === 'string' &&
                typeof row.rating === 'string' && validStanding(row.standing, value.problems.length, false));
    }

    function validResults(final) {
        if (!Array.isArray(final) || final.length !== entries.length) return false;
        const positions = new Set();
        return final.every(row => {
            if (!validStanding(row, data.problems.length, true) || !Number.isInteger(row.order) ||
                row.order < 0 || row.order >= entries.length || positions.has(row.order)) return false;
            positions.add(row.order);
            return true;
        });
    }

    function elapsed(seconds) {
        const hours = Math.floor(seconds / 3600);
        const minutes = String(Math.floor(seconds / 60) % 60).padStart(2, '0');
        return hours + ':' + minutes + ':' + String(seconds % 60).padStart(2, '0');
    }

    function problemCell(record, index, first) {
        const cell = element('td', 'problem');
        let state;
        let icon;
        let value = '';
        if (!record) {
            state = 'untried';
            icon = 'minus';
        } else if (record.pending) {
            state = 'pending';
            icon = 'question';
            if (record.points) value = points.format(record.points);
        } else {
            if (first) {
                state = 'first';
                icon = 'star';
            } else if (record.points === data.problems[index].points) {
                state = 'solved';
                icon = 'check';
            } else if (record.points) {
                state = 'partial';
                icon = 'adjust';
            } else {
                state = 'failed';
                icon = 'times';
            }
            if (data.format === 'vnoj' || state === 'partial') value = points.format(record.points);
            else if (record.time !== undefined) value = Math.floor(record.time / 60) + '′';
        }
        cell.classList.add(state);
        const marker = element('i', 'fa fa-' + icon);
        marker.setAttribute('aria-hidden', 'true');
        const label = state === 'failed' ? labels.failedCell : labels[state];
        const problem = element('span', 'label', data.problems[index].label);
        problem.setAttribute('aria-hidden', 'true');
        cell.append(problem, marker, element('span', 'sr-only', label), value ? ' ' + value : '');
        if (record?.tries) cell.append(element('small', '', labels.attempts + ' · ' + record.tries));
        if (data.format === 'vnoj' && record && !record.pending) {
            const time = record.time !== undefined ? elapsed(record.time) : '';
            const penalty = record.penalty ? '(' + record.penalty + ')' : '';
            if (time || penalty) cell.append(element('small', '', [time, penalty].filter(Boolean).join(' ')));
        }
        return cell;
    }

    function showRow(entry, final) {
        entry.final = final;
        entry.value = final ? results[entry.index] : entry.source.standing;
        const {row, source, value} = entry;
        const name = element('th', 'participant');
        name.scope = 'row';
        name.setAttribute('role', 'rowheader');
        name.append(element('span', source.rating, source.name));
        const penalty = data.format === 'icpc' ? value.penalty : elapsed(value.penalty);
        row.replaceChildren(element('td', 'place'), name, element('td', 'points', points.format(value.points)),
            element('td', 'penalty', penalty),
            ...value.cells.map((cell, index) => problemCell(cell, index, leaders[index] === entry)));
    }

    // While revealing, only compare visible solves. Use the saved tie decisions at both endpoints.
    function updateFirstSolves(finished) {
        data.problems.forEach((problem, index) => {
            let leader;
            for (const entry of entries) {
                if (finished || !revealed.length) {
                    const saved = finished ? results[entry.index] : entry.source.standing;
                    if (!saved.cells[index]?.first) continue;
                    leader = entry;
                    break;
                }
                const cell = entry.value.cells[index];
                if (!cell || cell.pending || cell.points !== problem.points) continue;
                const best = leader?.value.cells[index];
                const tiedFirst = cell.time === best?.time && entry.source.standing.cells[index]?.first;
                if (!best || cell.time < best.time || tiedFirst) {
                    leader = entry;
                }
            }
            const earlier = leaders[index];
            if (leader === earlier) return;
            leaders[index] = leader;
            for (const entry of [earlier, leader]) {
                if (!entry) continue;
                const cell = problemCell(entry.value.cells[index], index, entry === leader);
                entry.row.cells[index + 4].replaceWith(cell);
            }
        });
    }

    function showParticipant(entry) {
        if (!entry) {
            board.scrollTo(0, 0);
            return;
        }
        const bounds = board.getBoundingClientRect();
        const row = entry.row.getBoundingClientRect();
        const top = bounds.top + header.getBoundingClientRect().height;
        const bottom = bounds.top + board.clientHeight;
        if (row.top < top || row.bottom > bottom) {
            board.scrollTop += row.top - top - Math.max(0, (bottom - top - row.height) / 2);
        }
        if (board.scrollWidth <= board.clientWidth) return;
        const left = entry.row.cells[1].getBoundingClientRect().width;
        const first = entry.row.cells[entry.pending[0] + 4].getBoundingClientRect();
        const last = entry.row.cells[entry.pending[entry.pending.length - 1] + 4].getBoundingClientRect();
        const right = bounds.left + board.clientWidth;
        if (first.left < bounds.left + left || last.right > right) {
            board.scrollLeft += Math.min(first.left - bounds.left - left, last.right - right);
        }
    }

    function compare(a, b) {
        return b.value.points - a.value.points || a.value.penalty - b.value.penalty || a.value.tie - b.value.tie;
    }

    function stop() {
        clearTimeout(timer);
        playing = false;
        auto.classList.remove('playing');
        auto.querySelector('span').textContent = labels.play;
    }

    function updateBoard(changed) {
        // A whole participant is revealed at once. This preserves the stored LSO and penalty totals.
        const finished = revealed.length === progress.max;
        entries.sort((a, b) => compare(a, b) ||
            (finished ? results[a.index].order - results[b.index].order : a.index - b.index));
        updateFirstSolves(finished);
        if (current) current.row.classList.remove('current');
        current = null;
        let rank;
        let cursor = body.firstElementChild;
        entries.forEach((entry, index) => {
            if (!index || compare(entry, entries[index - 1])) rank = index + 1;
            if (entry.rank !== rank || !entry.row.cells[0].textContent) entry.row.cells[0].textContent = rank;
            entry.rank = rank;
            if (entry.row !== cursor) body.insertBefore(entry.row, cursor);
            else cursor = cursor.nextElementSibling;
            if (entry.pending.length && !entry.final) current = entry;
        });
        if (!current) stop();
        previous.disabled = restart.disabled = !revealed.length;
        auto.disabled = next.disabled = !current;
        progress.value = revealed.length;
        counter.textContent = revealed.length + ' / ' + progress.max;
        stage.textContent = current ? initialStage : labels.final;
        cue.hidden = !current;
        if (current) {
            current.row.classList.add('current');
            const problems = current.pending.map(index => data.problems[index].label);
            cue.querySelector('strong').textContent = current.source.name + ' · ' + problems.join(', ');
        }
        if (changed) {
            const {row, source, value} = changed;
            announcement.textContent = source.name + ' · #' + changed.rank + ' · ' + points.format(value.points);
            body.querySelector('.changed')?.classList.remove('changed');
            row.classList.add('changed');
        } else {
            announcement.textContent = '';
        }
        showParticipant(changed || current);
        setScrollable();
    }

    function start(value) {
        data = value;
        points = new Intl.NumberFormat(document.documentElement.lang, {maximumFractionDigits: data.precision});
        body.replaceChildren();
        board.removeAttribute('aria-hidden');
        if (!data.rows.length) {
            board.hidden = true;
            setMessage(labels.empty);
            return;
        }
        data.problems.forEach(problem => {
            const title = element('th', '', problem.label);
            title.scope = 'col';
            title.setAttribute('role', 'columnheader');
            header.append(title);
        });
        // Balance the last line on phones instead of stretching one problem to the entire width.
        const total = data.problems.length;
        if (total) table.style.setProperty('--columns', Math.ceil(total / Math.ceil(total / 5)));
        const fragment = document.createDocumentFragment();
        entries = data.rows.map((source, index) => {
            const pending = source.standing.cells.flatMap((cell, i) => cell?.pending ? [i] : []);
            const entry = {index, source, row: element('tr'), pending};
            showRow(entry, false);
            fragment.append(entry.row);
            return entry;
        });
        body.append(fragment);
        const count = entries.filter(entry => entry.pending.length).length;
        progress.max = count || 1;
        presentation.hidden = !count;
        legend.hidden = !data.problems.length;
        setMessage(count ? '' : labels.resolved);
        updateBoard();
    }

    function finishRequest() {
        request = null;
        board.removeAttribute('aria-busy');
        next.removeAttribute('aria-disabled');
        auto.removeAttribute('aria-disabled');
    }

    async function fetchStandings(reveal) {
        const url = new URL(labels.url, location.href);
        url.searchParams.set('view', 'standings');
        if (reveal) url.searchParams.set('reveal', '1');
        const controller = new AbortController();
        request = controller;
        const timeout = setTimeout(() => controller.abort(), 15000);
        setMessage(reveal ? labels.loadingResults : labels.loading);
        board.setAttribute('aria-busy', 'true');
        next.setAttribute('aria-disabled', 'true');
        if (!playing) auto.setAttribute('aria-disabled', 'true');
        try {
            if (!navigator.onLine) throw new Error();
            const response = await fetch(url, {signal: controller.signal, cache: 'no-store'});
            if (request !== controller) return false;
            if (controller.signal.aborted) throw new Error();
            if ([401, 403].includes(response.status) || response.redirected) {
                setMessage(labels.denied, 'reload');
                return false;
            }
            if (response.status === 409) {
                setMessage(labels.incomplete, 'retry');
                return false;
            }
            if (!response.ok) throw new Error();
            const value = await response.json();
            if (request !== controller) return false;
            if (controller.signal.aborted) throw new Error();
            if (!validStandings(value) || (!reveal && value.results !== undefined)) {
                setMessage(labels.incomplete, 'retry');
                return false;
            }
            if (reveal) {
                const {results: final, ...initial} = value;
                if (JSON.stringify(initial) !== JSON.stringify(data)) {
                    setMessage(labels.changed, 'reload');
                    return false;
                }
                if (!validResults(final)) {
                    setMessage(labels.incomplete, 'retry');
                    return false;
                }
                results = final;
                setMessage('');
            } else start(value);
            return true;
        } catch (error) {
            if (request === controller) setMessage(navigator.onLine ? labels.failed : labels.offline, 'retry');
            return false;
        } finally {
            clearTimeout(timeout);
            if (request === controller) {
                finishRequest();
                if (reveal && !results) stop();
                if (!data) {
                    body.replaceChildren();
                    board.hidden = true;
                }
            }
        }
    }

    async function advance() {
        if (request || !current) return;
        if (!results && !await fetchStandings(true)) return;
        const entry = current;
        revealed.push(entry);
        showRow(entry, true);
        const hadFocus = next === document.activeElement || auto === document.activeElement;
        updateBoard(entry);
        if (!current && hadFocus) previous.focus({preventScroll: true});
        if (playing) timer = setTimeout(advance, 3000);
    }

    function pause() {
        stop();
        if (request && data) {
            request.abort();
            finishRequest();
            setMessage('');
        }
    }

    function rewind(all) {
        pause();
        let entry;
        do {
            entry = revealed.pop();
            showRow(entry, false);
        } while (all && revealed.length);
        if (all) body.querySelector('.changed')?.classList.remove('changed');
        updateBoard(all ? null : entry);
        if (!revealed.length) next.focus({preventScroll: true});
    }

    auto.addEventListener('click', () => {
        if (playing) return pause();
        if (request) return;
        playing = true;
        auto.classList.add('playing');
        auto.querySelector('span').textContent = labels.playing;
        timer = setTimeout(advance, 1500);
    });
    next.addEventListener('click', () => {
        if (request) return;
        stop();
        advance();
    });
    previous.addEventListener('click', () => rewind(false));
    restart.addEventListener('click', () => rewind(true));
    retry.addEventListener('click', async () => {
        if (data) {
            next.focus();
            await advance();
        } else {
            placeholder();
            await fetchStandings(false);
            if (document.activeElement !== document.body) return;
            if (current) next.focus();
            else if (!retry.hidden) retry.focus();
            else if (!reload.hidden) reload.focus();
            else status.focus();
        }
    });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && !event.defaultPrevented) pause();
    });
    document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
    window.addEventListener('pagehide', pause);
    if (window.ResizeObserver) new ResizeObserver(setScrollable).observe(table);
    placeholder();
    fetchStandings(false);
}());
