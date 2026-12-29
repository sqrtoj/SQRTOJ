(function () {
    'use strict';
    var browser = document.querySelector('.submission-browser');
    if (!browser) return;
    var toggle = browser.querySelector('.filter-toggle');
    var facets = document.getElementById('submission-facets');
    var form = browser.querySelector('.submission-filters');
    var day = form.elements.date;
    var dayPanel = day.closest('.submission-day');
    var narrow = window.matchMedia('(max-width: 1120px)');
    var unavailable = new Set(Array.from(form.querySelectorAll('input[type=hidden]:not([name=stats_order])'), function (item) {
        return item.name;
    }));
    function updateCounts() {
        if (dayPanel) dayPanel.toggleAttribute('data-selected', Boolean(day.value || form.elements.since?.checked));
        if (toggle) {
            var count = facets.querySelectorAll('input:checked, option:checked:not([value=""])').length + unavailable.size;
            if (day.value || day.hasAttribute('aria-invalid')) count++;
            toggle.querySelector('span').textContent = count ? '(' + count + ')' : '';
        }
        facets.querySelectorAll('.submission-options:not(.submission-day)').forEach(function (options) {
            options.querySelector('summary span').textContent = options.querySelectorAll('input:checked').length || '';
        });
    }
    facets.addEventListener('change', updateCounts);
    day.addEventListener('invalid', function () {
        if (!dayPanel) return;
        if (toggle) toggle.parentElement.open = true;
        dayPanel.open = true;
    });
    day.addEventListener('input', function () {
        day.removeAttribute('aria-invalid');
        var error = document.getElementById('day-error');
        if (error) error.hidden = true;
        updateCounts();
    });
    window.addEventListener('pageshow', updateCounts);

    // Apply edits to the server's scoped destination, keeping its exclusions and any fixed problem.
    var destinations = new WeakMap();
    function removeChoice(query, name, value) {
        // Older browsers ignore the second argument to delete(), erasing sibling choices.
        var choices = query.getAll(name);
        query.delete(name);
        choices.forEach(function (choice) {
            if (choice !== value) query.append(name, choice);
        });
    }

    function keepEdits(event) {
        var link = event.target.closest('[data-search-tab], [data-remove-filter]');
        if (!link || event.defaultPrevented || !navigator.onLine) return;
        if (!destinations.has(link)) destinations.set(link, link.href);
        var target = new URL(destinations.get(link));
        var query = target.searchParams;
        Array.from(form.elements).forEach(function (input) {
            if (!input.name || input.type === 'hidden') return;
            if (input.name === 'username' && link.dataset.searchTab === 'my_submissions_tab') return;
            if (input.type === 'checkbox') {
                if (input.checked === input.defaultChecked) return;
                if (input.checked) query.append(input.name, input.value);
                else removeChoice(query, input.name, input.value);
                return;
            }
            var initial = input.tagName === 'SELECT' ? input.querySelector('[selected]')?.value || '' : input.defaultValue;
            if (input.value === initial) return;
            if (input.value.trim()) query.set(input.name, input.value.trim());
            else query.delete(input.name);
        });
        link.href = target.href;
    }
    ['click', 'auxclick', 'contextmenu'].forEach(function (name) {
        document.addEventListener(name, keepEdits);
    });

    if (toggle) {
        var advanced = toggle.parentElement;
        narrow.addEventListener('change', function () {
            if (narrow.matches) return;
            advanced.open = true;
            if (document.activeElement === toggle) facets.querySelector('summary').focus();
        });
    }

    var wide = window.matchMedia('(min-width: 1153px)');
    function fitActions(container) {
        container.querySelectorAll('.sub-management').forEach(function (panel) {
            var focused = panel.contains(document.activeElement);
            var moveFocus = wide.matches && document.activeElement === panel.querySelector('summary');
            panel.open = wide.matches || focused;
            panel.classList.toggle('inline-actions', wide.matches);
            if (moveFocus) {
                var target = panel.querySelector('a, button:enabled') ||
                    panel.closest('tr').querySelector('.row-actions a, [data-status-link], .sub-author a');
                if (target) target.focus();
            }
        });
    }
    wide.addEventListener('change', function () { fitActions(browser); });
    fitActions(browser);

    function closeOutside(event) {
        browser.querySelectorAll('details[open]:not(.inline-actions, .submission-advanced)').forEach(function (panel) {
            if (!panel.contains(event.target)) panel.open = false;
        });
    }
    document.addEventListener('click', closeOutside);
    document.addEventListener('focusin', closeOutside);
    browser.addEventListener('keydown', function (event) {
        if (event.key !== 'Escape' || event.isComposing || event.defaultPrevented) return;
        if (event.target.matches('input[type=search]') && event.target.value) return;
        var panel = event.target.closest('details[open]:not(.inline-actions, .submission-advanced)');
        if (!panel) {
            if (toggle && narrow.matches && advanced.open && facets.contains(event.target)) {
                advanced.open = false;
                toggle.focus();
            }
            return;
        }
        panel.open = false;
        panel.querySelector('summary').focus();
    });
    document.querySelectorAll('.submission-options').forEach(function (options) {
        var search = options.querySelector('[type=search]');
        if (search) setupChoiceSearch(search, options.querySelector('.submission-choices'), options.querySelector('[role=status]'));
    });

    var table = document.getElementById('submissions-table');
    var list = table.tBodies[0];
    var config = table.dataset;
    if (!config.scope || !window.event_dispatcher) return;

    var applied = new URL(location.href);
    var paused = applied.searchParams.getAll('paused').length === 1 && applied.searchParams.get('paused') === '1';
    applied.searchParams.delete('at');
    applied.searchParams.delete('paused');
    applied.searchParams.delete('relocated');
    applied.hash = '';
    var languages = applied.searchParams.getAll('language');
    var organization = Number(config.organization);
    var limit = Number(config.limit);
    var history = browser.querySelector('.submission-history');
    var returnRow = history.querySelector('[data-return-row]')?.dataset.returnRow;
    var controls = history.querySelector('.submission-live');
    var toggleUpdates = controls.querySelector('[data-pause]');
    var pauseLabel = toggleUpdates.title;
    var refresh = controls.querySelector('[data-refresh]');
    var feedback = history.querySelector('[data-feed-status]');
    var reload = feedback.nextElementSibling;
    var empty = history.querySelector('.empty-state');
    var rejudge = document.querySelector('.rejudge-all');
    var queue = new Set();
    var disconnected = false;
    var leaving = false;
    var needsPage = false;
    var manualRefresh = false;
    var failure = '';
    var request, refreshTimer;
    var scopeChanged = new Error('Submission view changed');

    function available() {
        return !leaving && !document.hidden && navigator.onLine && failure !== 'changed';
    }

    function following() {
        return available() && !paused && !disconnected && !failure;
    }

    function showState(updated) {
        var busy = Boolean(request?.page);
        var state = '';
        if (!navigator.onLine) state = 'offline';
        else if (busy) state = 'loading';
        else if (manualRefresh) state = 'waiting';
        else if (failure) state = failure;
        else if (paused) state = 'paused';
        else if (disconnected) state = 'disconnected';
        else if (updated) state = 'updated';
        var message = feedback.dataset[state] || '';
        if (message !== feedback.textContent) feedback.textContent = message;
        feedback.classList.toggle('visually-hidden', !state || state === 'updated' || state === 'loading');
        feedback.toggleAttribute('data-warning', Boolean(failure) || state === 'disconnected');
        if ((!failure || !navigator.onLine) && reload === document.activeElement) refresh.focus({preventScroll: true});
        reload.hidden = !failure || !navigator.onLine;
        refresh.setAttribute('aria-disabled', String(!navigator.onLine || busy || failure === 'changed'));
        refresh.setAttribute('aria-busy', String(busy));
        table.setAttribute('aria-busy', String(busy));
    }

    // Read the same server-filtered view as the current page. Never submit draft filters.
    async function read(updates, controller) {
        var url = new URL(applied);
        url.searchParams.set('updates', updates);
        var timer = setTimeout(function () { controller.abort(); }, 12000);
        try {
            var response = await fetch(url, {cache: 'no-store', redirect: 'manual', signal: controller.signal});
            if (response.type === 'opaqueredirect' || [401, 403, 404].includes(response.status)) throw scopeChanged;
            if (!response.ok) throw new Error('Cannot read submissions');
            var data = await response.json();
            if (typeof data?.scope !== 'string') throw new Error('Invalid submission response');
            if (data.scope !== config.scope) throw scopeChanged;
            return data;
        } finally {
            clearTimeout(timer);
        }
    }

    function requireReload() {
        interrupt();
        failure = 'changed';
        showState();
        if (history.contains(document.activeElement) || stats.contains(document.activeElement) ||
                rejudge === document.activeElement) reload.focus();
        list.replaceChildren();
        stats.replaceChildren();
        table.hidden = empty.hidden = stats.hidden = controls.hidden = true;
        if (rejudge) rejudge.hidden = true;
        history.querySelectorAll('.pagination').forEach(function (bar) { bar.remove(); });
    }

    var statsPending = false;
    var statsTimer, statsRequest;
    var stats = browser.querySelector('.submission-stats');
    var recovery = stats.querySelector('.stats-recovery');
    var chart = stats.querySelector('[data-stats-chart]');
    var categories = Array.from(stats.querySelectorAll('[data-category]'));

    function updateChart(values, total) {
        if (!chart) return;
        if (!total) {
            chart.hidden = true;
            chart.removeAttribute('aria-label');
            return;
        }
        var cursor = 0;
        var segments = values.map(function (count, index) {
            var start = cursor;
            cursor += count / total * 360;
            var row = categories[index];
            var color = getComputedStyle(row).getPropertyValue('--stats-color').trim() ||
                'var(--color-border-strong)';
            return color + ' ' + start + 'deg ' + cursor + 'deg';
        }).filter(function (segment, index) { return values[index] > 0; });
        chart.style.background = 'conic-gradient(' + segments.join(', ') + ')';
        chart.hidden = false;
        chart.setAttribute('aria-label', categories.map(function (row, index) {
            return row.querySelector('dt').textContent.trim() + ' ' + values[index];
        }).filter(function (_, index) { return values[index] > 0; }).join(', '));
    }

    function applyStats(data) {
        // Validate the whole snapshot before changing any value in the existing breakdown.
        if (!Number.isSafeInteger(data?.total) || data.total < 0 || !Array.isArray(data.categories) ||
                data.categories.length !== categories.length) return false;
        var counts = new Map(data.categories.map(function (entry) { return [entry?.code, entry?.count]; }));
        var values = categories.map(function (row) { return counts.get(row.dataset.category); });
        if (!values.every(function (count) { return Number.isSafeInteger(count) && count >= 0; }) ||
                values.reduce(function (total, count) { return total + count; }, 0) !== data.total) return false;
        stats.querySelector('#total-submission-count').textContent = data.total;
        stats.querySelector('dl').hidden = !data.total;
        categories.forEach(function (row, index) {
            row.hidden = !values[index];
            row.querySelector('.stats-count').textContent = values[index];
        });
        updateChart(values, data.total);
        return true;
    }

    function stopStats() {
        clearTimeout(statsTimer);
        statsTimer = null;
        if (statsRequest) statsRequest.abort();
        statsRequest = null;
        stats.removeAttribute('aria-busy');
    }

    async function readStats() {
        if (!stats.open || !available() || statsRequest || request?.page) return;
        clearTimeout(statsTimer);
        statsTimer = null;
        statsPending = false;
        var controller = new AbortController();
        statsRequest = controller;
        stats.setAttribute('aria-busy', 'true');
        try {
            var data = await read('stats', controller);
            if (controller !== statsRequest) return;
            if (!applyStats(data.results)) throw new Error('Invalid statistics');
            if (recovery.contains(document.activeElement)) stats.querySelector('summary').focus();
            recovery.hidden = true;
        } catch (error) {
            if (controller !== statsRequest) return;
            if (error === scopeChanged) return requireReload();
            recovery.hidden = false;
        } finally {
            if (controller === statsRequest) {
                statsRequest = null;
                stats.removeAttribute('aria-busy');
                if (statsPending) refreshStats();
            }
        }
    }

    function refreshStats() {
        statsPending = true;
        if (!stats.open || statsTimer || statsRequest || request?.page || !following()) return;
        statsTimer = setTimeout(readStats, Number(config.interval) * 1000);
    }

    recovery.querySelector('button').addEventListener('click', readStats);
    stats.addEventListener('toggle', function () {
        if (!stats.open) {
            if (statsRequest) statsPending = true;
            stopStats();
        } else if (statsPending && !needsPage && available()) readStats();
    });

    function selected(element) {
        var selection = window.getSelection();
        if (!selection || selection.isCollapsed) return false;
        for (var i = 0; i < selection.rangeCount; i++) {
            if (selection.getRangeAt(i).intersectsNode(element)) return true;
        }
        return false;
    }

    function readingPage(wholePage) {
        if (selected(history) || history.querySelector('.empty-state:focus-within') ||
                rejudge === document.activeElement) return true;
        return wholePage && (list.contains(document.activeElement) ||
            history.querySelector('.pagination:focus-within, .sub-management[open]:not(.inline-actions)'));
    }

    function readingRow(row) {
        return row && (row.contains(document.activeElement) || row.querySelector('.sub-management[open]:not(.inline-actions)'));
    }

    // Deferred replies and new events share the same one-page limit.
    function enqueue(id) {
        if (needsPage) return;
        queue.add(id);
        if (queue.size > limit) {
            queue.clear();
            needsPage = true;
        }
    }

    function validId(id) {
        return typeof id === 'string' && /^[1-9]\d*$/.test(id) && Number.isSafeInteger(Number(id));
    }

    function parseRows(data, requested) {
        if (typeof data.rows !== 'string' || !Array.isArray(data.ids) || data.ids.length > limit) {
            throw new Error('Invalid submission list');
        }
        var template = document.createElement('template');
        template.innerHTML = data.rows;
        var rows = Array.from(template.content.children);
        if (rows.length !== data.ids.length || (data.rows.trim() && !data.rows.trimEnd().endsWith('</tr>')) ||
                template.content.querySelector('script') ||
                !rows.every(function (row, index) {
                    var result = row.querySelector('.sub-result');
                    return row.matches('tr.submission-row') && validId(row.id) && data.ids[index] === row.id &&
                        row.cells.length === table.tHead.rows[0].cells.length &&
                        (!index || Number(row.id) < Number(rows[index - 1].id)) && (!requested || requested.includes(row.id)) &&
                        result?.dataset.id === row.id && result.dataset.status && row.dataset.handle &&
                        row.querySelector('.sub-author') && (config.showProblem === '1') === Boolean(row.querySelector('.sub-main'));
                })) throw new Error('Invalid submission row');
        fitActions(template.content);
        if (paused) updatePauseLinks(template.content);
        return rows;
    }

    function updatePagination(html) {
        if (typeof html !== 'string') throw new Error('Invalid pagination');
        var template = document.createElement('template');
        template.innerHTML = html;
        var next = template.content.firstElementChild;
        if (html && (!html.trimEnd().endsWith('</ul>') || template.content.children.length !== 1 ||
                !next?.matches('ul.pagination') || next.querySelector('script') ||
                !next.querySelector('[aria-current="page"]'))) throw new Error('Invalid pagination');
        if (paused) updatePauseLinks(template.content);
        var previous = history.querySelector('.top-pagination-bar .pagination');
        if (previous?.isEqualNode(next) || (!previous && !next)) return;
        previous?.remove();
        history.querySelector('.bottom-pagination-bar')?.remove();
        if (next) {
            controls.before(next);
            var bottom = document.createElement('div');
            bottom.className = 'bottom-pagination-bar';
            bottom.append(next.cloneNode(true));
            history.append(bottom);
        }
    }

    function patchRows(ids, rows) {
        var hasNext = Boolean(history.querySelector('.pagination'));
        var boundary = list.childElementCount >= limit ? Number(list.lastElementChild.id) : 0;
        var incomingById = new Map(rows.map(function (row) { return [row.id, row]; }));
        ids.forEach(function (id) {
            var row = document.getElementById(id);
            if (row && row.parentElement !== list) return;
            var incoming = incomingById.get(id);
            if (row) {
                if (readingRow(row)) return enqueue(id);
                if (incoming) row.replaceWith(incoming);
                else row.remove();
            } else if (incoming) {
                // An older update may not be the next row when a filtered run leaves this page.
                if (Number(id) < boundary) {
                    if (!hasNext) needsPage = true;
                    return;
                }
                var next = Array.from(list.children).find(function (item) { return Number(item.id) < Number(id); });
                list.insertBefore(incoming, next || null);
            }
        });
        // Refill a gap from page two, or obtain links when the first page fills up.
        if (hasNext ? list.childElementCount < limit : list.childElementCount > limit) needsPage = true;
        while (list.childElementCount > limit) {
            if (readingRow(list.lastElementChild)) {
                needsPage = true;
                break;
            }
            list.lastElementChild.remove();
        }
    }

    function render(data, ids) {
        var rows = parseRows(data, ids);
        if (readingPage(!ids)) {
            if (ids) ids.forEach(enqueue);
            else needsPage = true;
            return;
        }
        if (ids) {
            patchRows(ids, rows);
        } else {
            updatePagination(data.pagination);
            list.replaceChildren(...rows);
            manualRefresh = false;
        }
        table.hidden = !list.childElementCount;
        empty.hidden = !table.hidden;
        if (rejudge) rejudge.hidden = table.hidden;
        if (returnRow) restoreReturnTarget();
    }

    // Live snapshots replace anchors. A rejudge can also bring a missing attempt back.
    function restoreReturnTarget() {
        var row = document.getElementById(returnRow);
        if (!row || row.parentElement !== list) return;
        var target = row.querySelector('.sub-id a') || row.cells[0];
        if (target.hasAttribute('data-return-row')) return;
        var missing = history.querySelector('p[data-return-row]');
        var restoreFocus = missing === document.activeElement;
        if (missing) missing.remove();
        target.id = 'submission-' + returnRow;
        target.dataset.returnRow = returnRow;
        if (!target.matches('a')) target.tabIndex = -1;
        if (restoreFocus) target.focus();
    }

    async function load(ids) {
        var batch = {page: !ids, controller: new AbortController()};
        request = batch;
        if (batch.page) {
            needsPage = false;
            queue.clear();
            stopStats();
            showState();
        } else {
            ids.forEach(function (id) { queue.delete(id); });
        }
        try {
            var data = await read(ids ? ids.join(',') : 'page', batch.controller);
            if (request !== batch) return;
            render(data, ids);
            failure = '';
        } catch (error) {
            if (request !== batch) return;
            if (error === scopeChanged) return requireReload();
            manualRefresh = false;
            failure = 'failed';
            needsPage = true;
        } finally {
            if (request === batch) {
                request = null;
                if (batch.page || failure) showState(batch.page && !needsPage);
                if (batch.page && !needsPage) {
                    statsPending = true;
                    if (stats.open) readStats();
                }
                schedule();
            }
        }
    }

    function readyToRead() {
        // A requested snapshot may have been deferred by a selection, even while paused.
        return !request && (manualRefresh ? available() : following());
    }

    function schedule() {
        if (refreshTimer || (!needsPage && !queue.size) || !readyToRead()) return;
        refreshTimer = setTimeout(function () {
            refreshTimer = null;
            if (!readyToRead() || readingPage(needsPage)) return;
            if (needsPage) return load();
            var ids = Array.from(queue).filter(function (id) {
                return !readingRow(document.getElementById(id));
            });
            if (ids.length) load(ids);
        }, 350);
    }

    function interrupt() {
        clearTimeout(refreshTimer);
        refreshTimer = null;
        if (request) request.controller.abort();
        request = null;
        manualRefresh = false;
        stopStats();
        queue.clear();
        needsPage = true;
        showState();
    }

    function restore() {
        if (failure === 'failed') failure = '';
        showState();
        schedule();
    }

    function setPausedParameter(url) {
        if (paused) url.searchParams.set('paused', '1');
        else url.searchParams.delete('paused');
        return url.href;
    }

    function updatePauseLinks(root) {
        root.querySelectorAll('a[href*="?list="], .pagination a').forEach(function (link) {
            // Before insertion, links in a template have no document base URL.
            link.href = setPausedParameter(new URL(link.getAttribute('href'), location.href));
        });
    }

    function updatePauseControl() {
        toggleUpdates.toggleAttribute('data-paused', paused);
        toggleUpdates.title = paused ? toggleUpdates.dataset.resumeLabel : pauseLabel;
        toggleUpdates.setAttribute('aria-label', toggleUpdates.title);
        toggleUpdates.firstElementChild.hidden = paused;
        toggleUpdates.lastElementChild.hidden = !paused;
        updatePauseLinks(history);
    }

    if (paused) updatePauseControl();
    toggleUpdates.addEventListener('click', function () {
        paused = !paused;
        updatePauseControl();
        reload.href = setPausedParameter(new URL(location.href));
        try {
            window.history.replaceState(window.history.state, '', reload.href);
        } catch (error) {
            // Pausing still works if the browser limits history updates.
        }
        interrupt();
        if (!paused && available()) load();
    });
    refresh.addEventListener('click', function () {
        if (!available() || request?.page) return;
        interrupt();
        manualRefresh = true;
        failure = '';
        if (readingPage(true)) showState();
        else load();
    });

    history.addEventListener('focusout', schedule);
    list.addEventListener('toggle', schedule, true);
    if (rejudge) rejudge.addEventListener('focusout', schedule);
    document.addEventListener('selectionchange', schedule);
    document.addEventListener('visibilitychange', function () {
        if (document.hidden) interrupt();
        else schedule();
    });
    window.addEventListener('pagehide', function () {
        leaving = true;
        interrupt();
    });
    window.addEventListener('pageshow', function (event) {
        leaving = false;
        if (event.persisted) needsPage = true;
        showState();
        schedule();
    });
    window.addEventListener('offline', interrupt);
    window.addEventListener('online', restore);
    window.event_dispatcher.auto_reconnect = true;
    window.event_dispatcher.onconnectionchange(function (connected) {
        if (connected === !disconnected) return;
        disconnected = !connected;
        if (disconnected) {
            // The HTTP refresh can still finish while the event stream is down.
            if (!manualRefresh) interrupt();
        } else {
            needsPage = true;
            restore();
        }
    });
    window.event_dispatcher.on('submissions', function (message) {
        if (!following() || needsPage || !message ||
            !['update-submission', 'done-submission'].includes(message.type) ||
            (config.user && String(message.user) !== config.user) ||
            (config.problem && String(message.problem) !== config.problem) ||
            (config.contest && String(message.contest) !== config.contest) ||
            (languages.length && !languages.includes(message.language)) ||
            (organization && (!Array.isArray(message.organizations) || !message.organizations.includes(organization)))) return;
        var id = String(message.id);
        if (!validId(id) || (message.state === 'test-case' && !document.getElementById(id))) return;
        if (message.type === 'done-submission' || message.state !== 'test-case') refreshStats();
        enqueue(id);
        schedule();
    });
    controls.hidden = false;
    showState();
})();
