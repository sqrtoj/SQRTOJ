(function () {
    'use strict';

    var controls = document.querySelector('.contest-ranking-controls');
    var region = document.querySelector('[data-rankings]');
    var table = region.firstElementChild;
    var options = controls.querySelector('details');
    var applied = document.querySelector('.ranking-applied');
    var combined = controls.hasAttribute('data-combined');
    var personal = document.getElementById('show-personal-info-checkbox');
    var virtual = document.getElementById('show-virtual-participations-checkbox');
    var notifications = document.getElementById('show-ranking-notifications-checkbox');
    var update = document.querySelector('.ranking-update');
    var csv = controls.querySelector('[data-export]');
    var filterKey = (combined ? 'ranking-filter-selected-orgs-' : 'filter-selected-orgs-') + controls.dataset.key;
    var selected = new Set();

    function read(key) {
        try { return localStorage.getItem(key); } catch (error) { return null; }
    }

    function save(key, value) {
        try { localStorage.setItem(key, value); } catch (error) { /* Preferences are optional. */ }
    }

    function participants(source) {
        return Array.from(source.querySelectorAll('tbody tr[id]'));
    }

    function organizations(row) {
        var links = row.querySelectorAll('.organization a');
        return links.length ? Array.from(links, function (link) { return link.textContent.trim(); }) : [controls.dataset.other];
    }

    function closeOptions() {
        options.open = false;
        options.querySelector('summary').focus();
    }

    function renderFilters() {
        var buttons = Array.from(applied.querySelectorAll('button'));
        var index = buttons.indexOf(document.activeElement);
        var existing = new Set(buttons.map(function (button) { return button.value; }));
        buttons.forEach(function (button) {
            if (!selected.has(button.value)) button.remove();
        });
        selected.forEach(function (name) {
            if (existing.has(name)) return;
            var button = applied.querySelector('template').content.firstElementChild.cloneNode(true);
            button.value = name;
            button.querySelector('span').textContent = name;
            button.setAttribute('aria-label', applied.dataset.remove + ' ' + name);
            applied.append(button);
        });
        applied.hidden = !selected.size;
        if (index !== -1 && !buttons[index].isConnected) {
            var remaining = applied.querySelectorAll('button');
            (remaining[index] || remaining[index - 1] || options.querySelector('summary')).focus();
        }
    }

    function applyOptions() {
        if (!options) return;
        region.classList.toggle('show-personal-info', personal.checked);
        var rows = participants(table);
        if (selected.size) {
            var available = new Set(rows.flatMap(organizations));
            selected.forEach(function (name) {
                if (!available.has(name) || available.size <= 1) selected.delete(name);
            });
        }
        options.querySelector('summary span').textContent = selected.size ? '(' + selected.size + ')' : '';
        renderFilters();
        var position = 0;
        var rankInGroup = 0;
        var lastRank;
        rows.forEach(function (row) {
            var rank = row.cells[0];
            var absolute = rank.dataset.rank || rank.textContent.trim();
            rank.dataset.rank = absolute;
            row.hidden = selected.size > 0 && !organizations(row).some(function (name) { return selected.has(name); });
            if (row.hidden) return;
            if (!selected.size || !/^\d+$/.test(absolute)) {
                rank.textContent = absolute;
                return;
            }
            position++;
            if (lastRank !== absolute) rankInGroup = position;
            lastRank = absolute;
            rank.replaceChildren(String(rankInGroup), document.createElement('br'), '(' + absolute + ')');
        });
        // Total AC is computed for the full field and cannot be inferred for hidden scores.
        var totals = table.querySelector('[data-ranking-totals]');
        if (totals) totals.hidden = Boolean(selected.size);
        if (csv) csv.hidden = !rows.length;
        personal.closest('label').hidden = !rows.length;
        options.hidden = combined && !rows.length;
    }

    function initOptions() {
        var fieldset = options.querySelector('fieldset');
        var search = fieldset.querySelector('input');
        var list = options.querySelector('.ranking-organizations');
        var empty = options.querySelector('[data-no-organizations]');
        var stored = read(filterKey) || '[]';
        var names;
        try { names = JSON.parse(stored); } catch (error) { names = stored.split(','); }
        if (Array.isArray(names)) selected = new Set(names);
        function populate() {
            var choices = new Set();
            participants(table).forEach(function (row) {
                organizations(row).forEach(function (name) { choices.add(name); });
            });
            search.value = '';
            empty.hidden = true;
            list.replaceChildren();
            Array.from(choices).sort().forEach(function (name) {
                var input = document.createElement('input');
                input.type = 'checkbox';
                input.value = name;
                input.checked = selected.has(name);
                var label = document.createElement('label');
                label.append(input, name);
                list.append(label);
            });
            fieldset.hidden = choices.size <= 1;
        }
        function commit() {
            applyOptions();
            save(filterKey, JSON.stringify(Array.from(selected)));
            if (options.open) closeOptions();
            region.dispatchEvent(new Event('ranking:updated'));
        }
        function clearFilter() {
            selected.clear();
            commit();
        }
        region.addEventListener('ranking:clear-filter', clearFilter);
        applied.addEventListener('click', function (event) {
            var button = event.target.closest('button');
            if (button && selected.delete(button.value)) commit();
        });
        options.addEventListener('toggle', function () { if (options.open) populate(); });
        options.addEventListener('keydown', function (event) {
            if (event.isComposing || event.defaultPrevented || event.key !== 'Escape' || !options.open) return;
            event.preventDefault();
            closeOptions();
        });
        setupChoiceSearch(search, list, empty);
        fieldset.querySelector('[data-apply]').addEventListener('click', function () {
            selected = new Set(Array.from(list.querySelectorAll('input:checked'), function (item) { return item.value; }));
            commit();
        });
        fieldset.querySelector('[data-clear]').addEventListener('click', clearFilter);
        personal.checked = read('show-personal-info') === 'true';
        personal.addEventListener('change', function () {
            save('show-personal-info', String(personal.checked));
            region.classList.toggle('show-personal-info', personal.checked);
            region.dispatchEvent(new Event('ranking:updated'));
        });
        if (virtual) {
            var offline = controls.querySelector('[data-virtual-offline]');
            virtual.addEventListener('change', function () {
                if (!navigator.onLine) {
                    virtual.checked = virtual.defaultChecked;
                    offline.hidden = false;
                    return;
                }
                var url = new URL(location.href);
                url.searchParams.set('show_virtual', String(virtual.checked));
                location.assign(url);
            });
            window.addEventListener('online', function () { offline.hidden = true; });
            window.addEventListener('pageshow', function () {
                virtual.checked = virtual.defaultChecked;
                if (navigator.onLine) offline.hidden = true;
            });
        }
        if (notifications) {
            notifications.checked = read('show-ranking-notifications') !== 'false';
            notifications.addEventListener('change', function () {
                save('show-ranking-notifications', String(notifications.checked));
                update.hidden = true;
            });
        }
        applyOptions();
    }

    function csvCell(value) {
        var text = value.replace(/[\r\n]/g, '').trim();
        if (/^[=+\-@]/.test(text)) text = "'" + text;
        return '"' + text.replace(/"/g, '""') + '"';
    }

    function pendingText(cell) {
        var score = cell.querySelector('.pending-score');
        return [score?.textContent, cell.querySelector('a').title].filter(Boolean).join(' · ');
    }

    function download() {
        var lines = [];
        Array.from(table.rows).forEach(function (row) {
            if (row.hidden || row.hasAttribute('data-contest-groups')) return;
            var values = [];
            Array.from(row.cells).forEach(function (cell) {
                if (cell.classList.contains('rating-column')) return;
                if (cell.classList.contains('username')) {
                    values.push(cell.textContent);
                    if (!combined) values.push(controls.dataset.fullName);
                } else if (cell.classList.contains('user-name')) {
                    values.push(cell.dataset.username || row.id.slice(5));
                    if (!combined) values.push(cell.querySelector('.user-name-left .personal-info')?.textContent || '');
                } else if (cell.hasAttribute('data-pending')) {
                    values.push(pendingText(cell));
                } else {
                    var copy = cell.cloneNode(true);
                    copy.querySelectorAll('.solving-time').forEach(function (time) { time.remove(); });
                    copy.querySelectorAll('br').forEach(function (breakNode) { breakNode.replaceWith(' '); });
                    values.push(cell.dataset.code || copy.textContent);
                    // The exported username occupies two columns when full names are included.
                    var coversName = row.hasAttribute('data-ranking-totals') && cell.cellIndex === 0;
                    var span = cell.colSpan + (coversName && !combined ? 1 : 0);
                    for (var n = 1; n < span; n++) values.push('');
                }
            });
            lines.push(values.map(csvCell).join(','));
        });
        var link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob(['\uFEFF', lines.join('\r\n')], {type: 'text/csv;charset=utf-8'}));
        var now = new Date();
        var timestamp = [now.getFullYear(), now.getMonth() + 1, now.getDate(), now.getHours(),
            now.getMinutes(), now.getSeconds()].map(function (value) {
            return String(value).padStart(2, '0');
        }).join('-');
        link.download = 'ranking_' + controls.dataset.key + '_' + timestamp + '.csv';
        link.click();
        setTimeout(function () { URL.revokeObjectURL(link.href); }, 1000);
    }

    function initNavigation() {
        var arrows = controls.querySelector('.ranking-scroll');
        var previous = arrows.querySelector('[data-previous]');
        var next = arrows.querySelector('[data-next]');
        var scrollLabel = arrows.querySelector('.ranking-scroll-label');
        var position = arrows.querySelector('input');
        var pinned = 0;
        var navigation = document.getElementById('navigation');
        var timer = document.getElementById('contest-info');
        var announcements = document.getElementById('contest-updates');
        var topOffset = 0;

        // A horizontally scrolling parent prevents native sticky positioning
        // against the page. Move only the heading on boards wider than the page.
        function pinWideHeader() {
            if (!table.tHead) return;
            var bounds = region.getBoundingClientRect();
            var height = table.tHead.offsetHeight;
            var shift = Math.min(topOffset - bounds.top, bounds.height - height);
            table.tHead.style.transform = shift > 0 && height + topOffset < innerHeight / 2 ?
                'translateY(' + shift + 'px)' : '';
        }

        function updateScrollControls() {
            var limit = region.scrollWidth - region.clientWidth;
            if (limit <= 1 && arrows.contains(document.activeElement)) focusRegion();
            arrows.hidden = limit <= 1;
            position.value = limit > 1 ? Math.round(region.scrollLeft * 100 / limit) : 0;
            var headers = Array.from(table.querySelectorAll('thead th[data-label], thead th[data-code]'));
            var bounds = region.getBoundingClientRect();
            var start = bounds.left + pinned;
            var end = bounds.right;
            var visible = headers.filter(function (header) {
                var rect = header.getBoundingClientRect();
                return rect.width > 0 && rect.right > start && rect.left < end;
            });
            if (scrollLabel) {
                if (visible.length && headers.length) {
                    var first = headers.indexOf(visible[0]) + 1;
                    var last = headers.indexOf(visible[visible.length - 1]) + 1;
                    scrollLabel.textContent = scrollLabel.dataset.problemsLabel + ' ' + first + '–' + last + ' ' +
                        scrollLabel.dataset.ofLabel + ' ' + headers.length;
                } else {
                    scrollLabel.textContent = '';
                }
            }
            position.setAttribute('aria-valuetext', scrollLabel?.textContent || position.value + '%');
            previous.setAttribute('aria-disabled', String(region.scrollLeft <= 1));
            next.setAttribute('aria-disabled', String(region.scrollLeft >= limit - 1));
        }

        function measure() {
            pinned = table.querySelector('th.username')?.offsetWidth || 0;
            region.style.setProperty('--pinned-width', pinned + 'px');
            var visible = (region.clientWidth - pinned) / Math.max(1, region.scrollWidth - pinned);
            position.style.setProperty('--visible-share', visible * 100 + '%');
            topOffset = (navigation?.offsetHeight || 0) + (timer?.offsetHeight || 0) + (announcements?.offsetHeight || 0);
            region.style.setProperty('--standings-top', topOffset + 'px');
            var fits = region.scrollWidth <= region.clientWidth;
            region.toggleAttribute('data-fit', fits);
            if (fits) {
                window.removeEventListener('scroll', pinWideHeader);
                if (table.tHead) table.tHead.style.transform = '';
            } else {
                window.addEventListener('scroll', pinWideHeader, {passive: true});
                pinWideHeader();
            }
            updateScrollControls();
        }

        function page(direction) {
            var visible = region.clientWidth - pinned;
            region.scrollLeft += direction * Math.max(1, Math.floor(visible * 0.85));
        }
        previous.addEventListener('click', function () { if (region.scrollLeft > 1) page(-1); });
        next.addEventListener('click', function () {
            if (region.scrollLeft + region.clientWidth < region.scrollWidth - 1) page(1);
        });
        position.addEventListener('input', function () {
            region.scrollLeft = (region.scrollWidth - region.clientWidth) * position.valueAsNumber / 100;
        });
        // A native 1% step can be less than one pixel when the board almost fits.
        position.addEventListener('keydown', function (event) {
            if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
            var forward = event.key === 'ArrowRight' || event.key === 'ArrowUp';
            if (!forward && event.key !== 'ArrowLeft' && event.key !== 'ArrowDown') return;
            event.preventDefault();
            var task = table.querySelector('th[data-label], th[data-code]');
            var step = Math.min(task?.offsetWidth || previous.offsetWidth, region.clientWidth - pinned);
            region.scrollLeft += forward ? step : -step;
        });
        region.addEventListener('scroll', updateScrollControls, {passive: true});

        // The browser can consider a link visible even when a pinned cell covers it.
        region.addEventListener('focusin', function (event) {
            var target = event.target;
            if (!target.closest('td, th')) return;
            var viewport = region.getBoundingClientRect();
            var rect = target.getBoundingClientRect();
            if (!target.closest('.username, td.user-name:not(.full-name)')) {
                var start = viewport.left + pinned;
                var end = viewport.left + region.clientWidth;
                if (rect.left < start) region.scrollLeft += Math.floor(rect.left - start);
                else if (rect.right > end) region.scrollLeft += Math.ceil(rect.right - end);
            }
            var offset = topOffset;
            if (!target.closest('thead') && table.tHead.offsetHeight + offset < innerHeight / 2) {
                offset += table.tHead.offsetHeight;
            }
            if (rect.top < offset) window.scrollBy(0, Math.floor(rect.top - offset));
            else if (rect.bottom > innerHeight) window.scrollBy(0, Math.ceil(rect.bottom - innerHeight));
        });

        var observer = window.ResizeObserver && new ResizeObserver(measure);
        function observe() {
            if (observer) {
                observer.disconnect();
                if (navigation) observer.observe(navigation);
                if (timer) observer.observe(timer);
                if (announcements) observer.observe(announcements);
                observer.observe(region);
                observer.observe(table);
                if (table.tHead) observer.observe(table.tHead);
            }
            measure();
        }
        if (!observer) window.addEventListener('resize', measure);
        region.addEventListener('ranking:updated', observe);
        observe();
    }

    function announce(previous) {
        if (!notifications || !notifications.checked || controls.hasAttribute('data-restricted') ||
            table.hasAttribute('data-frozen') || previous.hasAttribute('data-frozen')) {
            update.hidden = true;
            return;
        }
        var headers = table.querySelectorAll('th[data-label]');
        var oldRows = new Map(participants(previous).map(function (row) { return [row.id, row]; }));
        var changes = [];
        participants(table).forEach(function (row) {
            var before = oldRows.get(row.id);
            var rank = row.cells[0].dataset.rank;
            if (row.hidden || !/^\d+$/.test(rank) || changes.length >= 3) return;
            var results = [];
            headers.forEach(function (header) {
                var index = header.cellIndex;
                var cell = row.cells[index];
                var oldCell = before && before.cells[index];
                if (!cell || !cell.textContent.trim() || (oldCell && oldCell.textContent === cell.textContent &&
                    oldCell.dataset.submissionResult === cell.dataset.submissionResult)) return;
                if (cell.hasAttribute('data-pending')) {
                    results.push(header.dataset.label + ' ' + pendingText(cell));
                    return;
                }
                var score = cell.cloneNode(true);
                score.querySelectorAll('.solving-time, .solving-time-minute, .visually-hidden').forEach(function (time) {
                    time.remove();
                });
                score = score.textContent.trim();
                var result = cell.dataset.submissionResult || '';
                results.push([header.dataset.label, score, result].filter(Boolean).join(' '));
            });
            var oldRank = before && before.cells[0].dataset.rank;
            if (!results.length && (!before || rank === oldRank)) return;
            var name = row.querySelector('.user-name-left a');
            if (!name) return;
            changes.push([name.textContent, results.join(', '),
                (oldRank && oldRank !== rank ? '#' + oldRank + ' → ' : '') + '#' + rank].filter(Boolean).join(' · '));
        });
        if (!changes.length) return;
        update.hidden = false;
        update.querySelector('span').textContent = changes.join('   /   ');
    }

    function focusRegion() {
        if (!region.hasAttribute('tabindex')) region.tabIndex = -1;
        region.focus();
    }

    function restoreFocus(active, row) {
        var replacement = row.id ? document.getElementById(row.id) : table.tHead?.rows[0];
        if (replacement && table.contains(replacement) && !replacement.hidden) {
            var target = Array.from(replacement.querySelectorAll('a, button')).find(function (item) {
                if (active.tagName !== item.tagName) return false;
                if (item.tagName === 'A') return active.href === item.href;
                return active.form?.action === item.form?.action && active.title === item.title;
            });
            target = target || replacement.querySelector('.user-name-left a, .wrap-name');
            if (target && target.offsetHeight) {
                target.focus({preventScroll: true});
                return;
            }
        }
        focusRegion();
    }

    function parseStandings(html) {
        // HTML parsing repairs a truncated table, even halfway through a score.
        var markup = html.trim();
        var fragment = document.createElement('template');
        fragment.innerHTML = markup;
        var next = fragment.content.firstElementChild;
        if (fragment.content.childNodes.length !== 1 || !next) return null;
        if (next.matches('div[data-ranking-empty]')) {
            return markup.endsWith('</div>') && next.querySelector('.empty-state-message') &&
                next.querySelector('a[href]') ? next : null;
        }
        if (!markup.endsWith('</table>') || !next.matches('table#ranking-table') ||
            !next.tHead?.querySelector('th.username') || next.tBodies.length !== 1) return null;
        var columns = next.tHead.rows[0].cells.length;
        var rows = participants(next);
        if (!rows.length || columns < 3 || rows.some(function (row) {
            return !row.id.startsWith('user-') || row.cells.length !== columns ||
                !row.cells[0].classList.contains('rank-cell') || !row.cells[1].classList.contains('user-name');
        })) return null;
        return next;
    }

    function replaceStandings(html) {
        var next = parseStandings(html);
        if (!next) throw new Error('Invalid standings');
        var empty = next.hasAttribute('data-ranking-empty');
        var active = document.activeElement;
        var control = active.closest('.ranking-toolbar, .contest-ranking-controls, .ranking-update, .ranking-applied');
        var frozen = next.hasAttribute('data-frozen');
        document.querySelector('[data-frozen-warning]').hidden = !frozen;
        if (notifications) notifications.closest('label').hidden = frozen;
        var previous = table;
        var row = table.contains(active) && active.closest('tr');
        var left = region.scrollLeft;
        previous.replaceWith(next);
        table = next;
        register_time($(table).find('.time-with-rel'));
        applyOptions();
        region.dispatchEvent(new Event('ranking:updated'));
        update.hidden = true;
        if (!empty) announce(previous);
        region.scrollLeft = left;
        if (row) restoreFocus(active, row);
        else if (previous.contains(active)) focusRegion();
        else if (control && !active.getClientRects().length &&
            (document.activeElement === active || document.activeElement === document.body)) focusRegion();
    }

    function watchStandings() {
        var refresh = controls.querySelector('[data-refresh]');
        var warning = controls.querySelector('.ranking-connection [role=status]');
        var interval = Math.max(Number(controls.dataset.cache) * 1000, window.event_dispatcher ? 60000 : 5000);
        var timer;
        var busy = false;
        var pending = false;
        var eventScheduled = false;
        var failures = 0;

        function schedule(delay) {
            clearTimeout(timer);
            if (!navigator.onLine) warning.hidden = false;
            if (document.hidden || !navigator.onLine || table.hasAttribute('data-ended')) return;
            timer = setTimeout(reload, delay);
        }

        async function reload() {
            eventScheduled = false;
            if (busy) {
                pending = true;
                return;
            }
            if (!navigator.onLine || document.hidden) return schedule(0);
            clearTimeout(timer);
            busy = true;
            refresh.setAttribute('aria-disabled', 'true');
            region.setAttribute('aria-busy', 'true');
            var url = new URL(location.href);
            url.searchParams.set('raw', '');
            try {
                var html = await $.ajax({url: url.href, dataType: 'text', timeout: 15000, cache: false});
                replaceStandings(html);
                warning.hidden = navigator.onLine;
                failures = 0;
            } catch (error) {
                warning.hidden = false;
                failures++;
            } finally {
                refresh.removeAttribute('aria-disabled');
                region.removeAttribute('aria-busy');
                busy = false;
                var retry = Math.min(60000, 3000 * Math.pow(2, failures));
                schedule(failures ? retry : pending ? 500 : interval);
                pending = false;
            }
        }

        refresh.addEventListener('click', function () { if (!busy) reload(); });
        window.addEventListener('offline', function () { schedule(0); });
        window.addEventListener('online', reload);
        document.addEventListener('visibilitychange', function () { schedule(0); });
        if (window.event_dispatcher) {
            window.event_dispatcher.auto_reconnect = true;
            window.event_dispatcher.on(controls.dataset.live, function (data) {
                if (!data || data.type !== 'update' || eventScheduled) return;
                eventScheduled = true;
                schedule(350);
            });
        }
        schedule(interval);
    }

    if (options) initOptions();
    initNavigation();
    update.querySelector('button').addEventListener('click', function () {
        update.hidden = true;
        var refresh = controls.querySelector('[data-refresh]');
        (refresh?.offsetHeight ? refresh : controls.querySelector('summary')).focus();
    });
    if (csv) csv.addEventListener('click', download);
    if (controls.dataset.live) watchStandings();
    controls.hidden = false;
})();
