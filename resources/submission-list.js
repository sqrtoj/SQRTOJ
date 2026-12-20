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
    var unavailable = new Set(Array.from(form.querySelectorAll('input[type=hidden]'), function (item) {
        return item.name;
    }));
    function updateCounts() {
        if (dayPanel) dayPanel.toggleAttribute('data-selected', Boolean(day.value));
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
    if (!config.url || !window.event_dispatcher) return;

    var filters = new URLSearchParams(location.search);
    var statuses = filters.getAll('status');
    var languages = filters.getAll('language');
    var organization = Number(filters.get('organization'));
    var limit = Number(config.limit);
    var warning = document.querySelector('.submission-disconnected');
    var empty = document.querySelector('.submission-history .empty-state');
    var queue = new Set();
    var refreshTimer, statsTimer;
    var loading = false;
    var statsPending = false;
    var incomplete = false;

    function showWarning() {
        incomplete = true;
        warning.hidden = false;
    }

    var stats = browser.querySelector('.submission-stats');
    var recovery = stats.querySelector('.stats-recovery');
    var categories = Array.from(stats.querySelectorAll('[data-category]'));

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
            var meter = row.querySelector('meter');
            meter.max = data.total || 1;
            meter.value = values[index];
            row.querySelector('span').textContent = values[index];
        });
        return true;
    }

    function readStats() {
        clearTimeout(statsTimer);
        statsTimer = null;
        if (stats.hasAttribute('aria-busy')) return;
        if (document.hidden || !navigator.onLine) {
            statsPending = true;
            return;
        }
        statsPending = false;
        stats.setAttribute('aria-busy', 'true');
        var url = new URL(location.href);
        url.searchParams.set('results', '');
        $.ajax({url: url.href, dataType: 'json', timeout: 12000}).done(function (data) {
            var valid = applyStats(data);
            if (valid && recovery.contains(document.activeElement)) stats.querySelector('summary').focus();
            recovery.hidden = valid;
        }).fail(function () {
            recovery.hidden = false;
            if (!navigator.onLine) statsPending = true;
        }).always(function () {
            stats.removeAttribute('aria-busy');
            if (statsPending) refreshStats();
        });
    }

    function refreshStats() {
        statsPending = true;
        if (statsTimer || stats.hasAttribute('aria-busy') || document.hidden || !navigator.onLine) return;
        statsTimer = setTimeout(readStats, Number(config.interval) * 1000);
    }

    recovery.querySelector('button').addEventListener('click', readStats);

    function trimRows() {
        while (list.childElementCount > limit) {
            var last = list.lastElementChild;
            if (last.contains(document.activeElement)) {
                if (list.childElementCount === limit + 1) break;
                last = last.previousElementSibling;
            }
            last.remove();
        }
    }

    function removeRow(id) {
        var row = document.getElementById(id);
        if (!row || row.parentElement !== list) return;
        if (row.contains(document.activeElement)) {
            queue.add(id);
            return;
        }
        row.remove();
        if (!list.childElementCount) {
            table.hidden = true;
            empty.hidden = false;
        }
    }

    function renderRow(id, html) {
        var template = document.createElement('template');
        template.innerHTML = html;
        var incoming = template.content.querySelector('tr.submission-row');
        var result = incoming && incoming.querySelector('.sub-result');
        if (!result || incoming.id !== id || result.dataset.id !== id || !result.dataset.status ||
                !incoming.dataset.handle || !incoming.querySelector('.sub-author') ||
                (config.showProblem === '1') !== Boolean(incoming.querySelector('.sub-main'))) return showWarning();
        if ((config.day && incoming.querySelector('.sub-date time')?.dataset.day !== config.day) ||
                (config.username && config.username.toLowerCase() !== incoming.dataset.handle.toLowerCase()) ||
                (config.code && config.code !== incoming.dataset.code) ||
                (languages.length && !languages.includes(incoming.dataset.language)) ||
                (statuses.length && !statuses.includes(result.dataset.status) &&
                    !statuses.includes(result.dataset.result))) return removeRow(id);
        var row = document.getElementById(id);
        if (row && row.parentElement !== list) return;
        // Keep the keyboard target, selection and scroll position until focus leaves the row.
        if (row && row.contains(document.activeElement)) {
            queue.add(id);
            return;
        }
        fitActions(incoming);
        if (row) row.replaceWith(incoming);
        else {
            var next = Array.from(list.children).find(function (element) { return Number(element.id) < Number(id); });
            if (!next && list.childElementCount >= limit) return;
            list.insertBefore(incoming, next || null);
            empty.hidden = true;
            table.hidden = false;
        }
        trimRows();
    }

    function schedule() {
        if (!queue.size || loading || refreshTimer || document.hidden || !navigator.onLine) return;
        refreshTimer = setTimeout(function () {
            refreshTimer = null;
            if (document.hidden || !navigator.onLine) return;
            var updates = Array.from(queue).filter(function (id) {
                var row = document.getElementById(id);
                return !row || !row.contains(document.activeElement);
            }).slice(0, 5);
            if (!updates.length) return;
            loading = true;
            Promise.all(updates.map(function (id) {
                queue.delete(id);
                return $.ajax({
                    url: config.url, data: {id: id, show_problem: config.showProblem},
                    timeout: 12000, dataType: 'text', cache: false
                }).then(function (html) { renderRow(id, html); }, function (xhr) {
                    // Visibility can change during a contest freeze.
                    if (xhr.status === 404 || xhr.status === 403) removeRow(id);
                    else if (!navigator.onLine) queue.add(id);
                    else showWarning();
                });
            })).finally(function () {
                loading = false;
                schedule();
            });
        }, 350);
    }

    function resumeReads() {
        if (statsPending) refreshStats();
        schedule();
    }

    list.addEventListener('focusout', function () {
        // Wait for the next target. A Tab within the final row must not remove it.
        if (list.childElementCount > limit) requestAnimationFrame(trimRows);
        schedule();
    });
    document.addEventListener('visibilitychange', resumeReads);
    window.addEventListener('online', resumeReads);
    window.event_dispatcher.auto_reconnect = true;
    window.event_dispatcher.onconnectionchange(function (connected) {
        if (!warning.contains(document.activeElement)) warning.hidden = connected && !incomplete;
        if (connected) resumeReads();
    });
    window.event_dispatcher.on('submissions', function (message) {
        if (!message || !['update-submission', 'done-submission'].includes(message.type) ||
            (config.user && String(message.user) !== config.user) ||
            (config.problem && String(message.problem) !== config.problem) ||
            (config.contest && String(message.contest) !== config.contest) ||
            (languages.length && !languages.includes(message.language)) ||
            (organization && (!Array.isArray(message.organizations) || !message.organizations.includes(organization)))) return;
        var id = String(message.id);
        if (!/^[1-9]\d*$/.test(id) || !Number.isSafeInteger(Number(id))) return;
        if (message.type === 'done-submission') refreshStats();
        if (message.state === 'test-case' && !document.getElementById(id)) return;
        if (queue.size >= limit && !queue.has(id)) return showWarning();
        queue.add(id);
        schedule();
    });
})();
