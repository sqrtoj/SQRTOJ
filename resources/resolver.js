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
    const speed = document.getElementById('speed');
    const freeze = document.getElementById('freeze');
    const remaining = document.getElementById('remaining');
    const retry = document.getElementById('retry');
    const reload = document.getElementById('reload');
    const finalRankings = document.getElementById('final-rankings');
    const legend = main.querySelector('.legend');
    const frozenLegend = document.getElementById('frozen-legend');
    const revealed = [];
    const leaders = [];
    let data;
    let points;
    let results;
    let entries;
    let current;
    let opened = 0;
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
        status.parentNode.classList.toggle('error', recovery === 'reload' || recovery === 'retry');
        retry.hidden = recovery !== 'retry';
        reload.hidden = recovery !== 'reload' && recovery !== 'refresh';
        if (document.activeElement.closest('.controls')) {
            if (recovery === 'retry') retry.focus();
            if (recovery === 'reload') reload.focus();
        }
        if (recovery === 'reload') {
            next.disabled = auto.disabled = speed.disabled = true;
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

    function validTotals(standing) {
        return standing && [standing.points, standing.penalty, standing.tie].every(Number.isFinite);
    }

    function validStanding(standing, count, final) {
        return validTotals(standing) && Array.isArray(standing.cells) && standing.cells.length === count &&
            standing.cells.every(cell => validCell(cell, final));
    }

    function validSteps(row) {
        const pending = new Set(row.standing.cells.flatMap((cell, i) => cell?.pending ? [i] : []));
        return Array.isArray(row.steps) && row.steps.every(step =>
            Array.isArray(step) && step.length && step.every(index => pending.delete(index))) && !pending.size;
    }

    function validStandings(value) {
        return value && ['icpc', 'vnoj'].includes(value.format) && Number.isInteger(value.precision) &&
            Number.isInteger(value.freezeMinutes) && value.freezeMinutes >= 0 &&
            value.precision >= 0 && value.precision <= 10 && Array.isArray(value.problems) &&
            value.problems.every(problem => problem && typeof problem.label === 'string' && Number.isFinite(problem.points)) &&
            Array.isArray(value.rows) && value.rows.every(row => row && typeof row.name === 'string' &&
                typeof row.rating === 'string' && validStanding(row.standing, value.problems.length, false) && validSteps(row));
    }

    function validResults(final) {
        if (!Array.isArray(final) || final.length !== entries.length) return false;
        const positions = new Set();
        return final.every((row, index) => {
            if (!validStanding(row, data.problems.length, true) || !Number.isInteger(row.order) ||
                row.order < 0 || row.order >= entries.length || positions.has(row.order)) return false;
            const steps = data.rows[index].steps;
            if (steps.length > 1 && (!Array.isArray(row.intermediate) ||
                row.intermediate.length !== steps.length - 1 || !row.intermediate.every(validTotals))) return false;
            positions.add(row.order);
            return true;
        });
    }

    function elapsed(seconds) {
        const hours = Math.floor(seconds / 3600);
        const minutes = String(Math.floor(seconds / 60) % 60).padStart(2, '0');
        return hours + ':' + minutes + ':' + String(seconds % 60).padStart(2, '0');
    }

    function cellState(record, index, first) {
        if (!record) return 'untried';
        if (record.pending) return 'pending';
        if (first) return 'first';
        if (record.points === data.problems[index].points) return 'solved';
        return record.points ? 'partial' : 'failed';
    }

    function cellLabel(state) {
        return state === 'failed' ? labels.failedCell : labels[state];
    }

    const icons = {pending: 'question', first: 'star', solved: 'check', partial: 'adjust', failed: 'times'};

    function problemCell(record, index, first) {
        const state = cellState(record, index, first);
        const cell = element('td', 'problem ' + state);
        let value = '';
        if (record?.pending) {
            if (record.points) value = points.format(record.points);
        } else if (record) {
            if (data.format === 'vnoj' || state === 'partial') value = points.format(record.points);
            else if (record.time !== undefined) value = Math.floor(record.time / 60) + '′';
        }
        const problem = element('span', 'label', data.problems[index].label);
        problem.setAttribute('aria-hidden', 'true');
        cell.append(problem);
        if (icons[state]) {
            const marker = element('i', 'fa fa-' + icons[state]);
            marker.setAttribute('aria-hidden', 'true');
            cell.append(marker);
        }
        cell.append(element('span', 'sr-only', cellLabel(state)), value ? ' ' + value : '');
        if (record?.tries) {
            const tries = element('small', 'attempts');
            tries.title = labels.attempts + ' · ' + record.tries;
            tries.append(element('span', 'sr-only', labels.attempts + ' '), '×' + record.tries);
            cell.append(tries);
        }
        if (data.format === 'vnoj' && record && !record.pending) {
            const time = record.time !== undefined ? elapsed(record.time) : '';
            const penalty = record.penalty ? '(' + record.penalty + ')' : '';
            if (time || penalty) cell.append(element('small', '', [time, penalty].filter(Boolean).join(' ')));
        }
        return cell;
    }

    function visibleStanding(entry) {
        const {source, step, index} = entry;
        if (!step) return source.standing;
        const result = results[index];
        if (step === source.steps.length) return result;
        const cells = source.standing.cells.slice();
        for (const group of source.steps.slice(0, step)) {
            for (const column of group) cells[column] = result.cells[column];
        }
        return {...result.intermediate[step - 1], cells};
    }

    function showRow(entry) {
        entry.value = visibleStanding(entry);
        const {row, source, value} = entry;
        const name = element('th', 'participant');
        name.scope = 'row';
        name.setAttribute('role', 'rowheader');
        name.title = source.name;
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

    function showParticipant(entry, columns) {
        if (!entry) {
            board.scrollTo(0, 0);
            return;
        }
        const bounds = board.getBoundingClientRect();
        const top = bounds.top + header.getBoundingClientRect().height;
        const bottom = bounds.top + board.clientHeight;
        const row = entry.row.getBoundingClientRect();
        const first = entry.row.cells[columns[0] + 4].getBoundingClientRect();
        const last = entry.row.cells[columns[columns.length - 1] + 4].getBoundingClientRect();
        // Stacked problems can be taller than the viewport. Keep the reveal itself visible.
        const target = row.height <= bottom - top ? row : first;
        if (target.top < top || target.bottom > bottom) {
            board.scrollTop += target.top - top - Math.max(0, (bottom - top - target.height) / 2);
        }
        if (board.scrollWidth <= board.clientWidth) return;
        const left = entry.row.cells[1].getBoundingClientRect().width;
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
        auto.title = labels.play + ' (A)';
    }

    function teamAndTasks(entry, columns) {
        const name = element('span', 'team-name', entry.source.name);
        name.title = entry.source.name;
        const tasks = columns.map(index => data.problems[index].label).join(', ');
        return [name, ' · ' + tasks];
    }

    function showLastResult(last) {
        announcement.replaceChildren();
        body.querySelector('.changed')?.classList.remove('changed');
        if (!last) return;
        const {entry, columns, rank} = last;
        entry.row.classList.add('changed');
        const place = rank === entry.rank ? '#' + rank : '#' + rank + ' → #' + entry.rank;
        const team = element('b');
        team.append(...teamAndTasks(entry, columns));
        announcement.append(labels.last + ' ', team, ' · ');
        if (columns.length === 1) {
            const [index] = columns;
            const state = cellState(entry.value.cells[index], index, leaders[index] === entry);
            announcement.append(element('span', state, cellLabel(state)), ' · ');
        }
        announcement.append(element('span', 'sr-only', labels.rank + ' '), element('b', 'movement', place));
    }

    function updateBoard() {
        const finished = opened === progress.max;
        entries.sort((a, b) => compare(a, b) ||
            (finished ? results[a.index].order - results[b.index].order : a.index - b.index));
        updateFirstSolves(finished);
        if (current) {
            current.row.classList.remove('current');
            current.row.querySelectorAll('.next-cell').forEach(cell => cell.classList.remove('next-cell'));
        }
        current = null;
        let rank;
        let cursor = body.firstElementChild;
        entries.forEach((entry, index) => {
            if (!index || compare(entry, entries[index - 1])) rank = index + 1;
            if (entry.rank !== rank || !entry.row.cells[0].textContent) entry.row.cells[0].textContent = rank;
            entry.rank = rank;
            if (entry.row !== cursor) body.insertBefore(entry.row, cursor);
            else cursor = cursor.nextElementSibling;
            if (entry.step < entry.source.steps.length) current = entry;
        });
        if (!current) stop();
        previous.disabled = restart.disabled = !revealed.length;
        speed.disabled = auto.disabled = next.disabled = !current;
        progress.value = opened;
        counter.textContent = opened + ' / ' + progress.max;
        remaining.textContent = current ? progress.max - opened : 0;
        freeze.hidden = !data.freezeMinutes || finished;
        frozenLegend.hidden = !current;
        if (finalRankings) finalRankings.hidden = !finished || !results;
        stage.textContent = current ? initialStage : labels.final;
        cue.hidden = !current;
        if (current) {
            current.row.classList.add('current');
            const upcoming = current.source.steps[current.step];
            for (const index of upcoming) current.row.cells[index + 4].classList.add('next-cell');
            cue.querySelector('strong').replaceChildren(...teamAndTasks(current, upcoming));
        }
        const last = revealed[revealed.length - 1];
        showLastResult(last);
        // A solve can move the last team to the top. Keep the operator's next target in view.
        showParticipant(current || last?.entry, current ? current.source.steps[current.step] : last?.columns);
        setScrollable();
    }

    function start(value) {
        data = value;
        points = new Intl.NumberFormat(document.documentElement.lang, {maximumFractionDigits: data.precision});
        body.replaceChildren();
        board.removeAttribute('aria-hidden');
        document.getElementById('freeze-time').textContent = data.freezeMinutes;
        freeze.hidden = !data.freezeMinutes;
        if (!data.rows.length) {
            board.hidden = true;
            setMessage(labels.empty, 'refresh');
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
        if (total) {
            table.style.setProperty('--columns', Math.ceil(total / Math.ceil(total / 5)));
            table.style.setProperty('--wide-columns', Math.ceil(total / Math.ceil(total / 12)));
        }
        const fragment = document.createDocumentFragment();
        let count = 0;
        entries = data.rows.map((source, index) => {
            for (const group of source.steps) count += group.length;
            const entry = {index, source, row: element('tr'), step: 0};
            showRow(entry);
            fragment.append(entry.row);
            return entry;
        });
        body.append(fragment);
        progress.max = count || 1;
        presentation.hidden = !count;
        legend.hidden = !data.problems.length;
        if (count) setMessage('');
        else setMessage(data.freezeMinutes ? labels.resolved : labels.unfrozen, 'refresh');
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
        if (request || !current || next.disabled) return;
        if (!results && !await fetchStandings(true)) return;
        const entry = current;
        const columns = entry.source.steps[entry.step++];
        opened += columns.length;
        revealed.push({entry, columns, rank: entry.rank});
        showRow(entry);
        const hadFocus = [next, auto, speed].includes(document.activeElement);
        updateBoard();
        if (!current && hadFocus) previous.focus({preventScroll: true});
        if (playing) timer = setTimeout(advance, Number(speed.value));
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
        if (all) {
            for (const entry of new Set(revealed.map(step => step.entry))) {
                entry.step = 0;
                showRow(entry);
            }
            revealed.length = opened = 0;
        } else {
            const {entry, columns} = revealed.pop();
            entry.step--;
            opened -= columns.length;
            showRow(entry);
        }
        updateBoard();
        if (!revealed.length) next.focus({preventScroll: true});
    }

    auto.addEventListener('click', () => {
        if (playing) return pause();
        if (request) return;
        playing = true;
        auto.classList.add('playing');
        auto.querySelector('span').textContent = labels.playing;
        auto.title = labels.playing + ' (A)';
        timer = setTimeout(advance, Math.min(1500, Number(speed.value)));
    });
    speed.addEventListener('change', () => {
        if (!playing || request) return;
        clearTimeout(timer);
        timer = setTimeout(advance, Number(speed.value));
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
        if (event.defaultPrevented || event.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
        if (event.key === 'Escape') return pause();
        if (presentation.hidden || event.repeat) return;
        if (event.target === document.body && event.key === 'Enter' && !next.disabled) {
            event.preventDefault();
            next.focus();
            return;
        }
        // Letter shortcuts apply only while a playback button has focus.
        if (!event.target.closest('.controls button')) return;
        const action = {n: next, arrowright: next, arrowleft: previous, a: auto, r: restart}[event.key.toLowerCase()];
        if (action && !action.disabled) {
            event.preventDefault();
            action.click();
        }
    });
    document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
    window.addEventListener('pagehide', pause);
    if (window.ResizeObserver) {
        const resize = new ResizeObserver(() => {
            setScrollable();
            if (current) showParticipant(current, current.source.steps[current.step]);
        });
        resize.observe(board);
        resize.observe(table);
    }
    stop();
    placeholder();
    fetchStandings(false);
}());
