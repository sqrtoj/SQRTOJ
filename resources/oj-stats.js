(function () {
    'use strict';

    var form = document.getElementById('stats-query');
    var labels = form.dataset;
    var fields = form.elements;
    var start = fields.start_date;
    var end = fields.end_date;
    var error = document.getElementById('stats-error');
    var progress = document.getElementById('stats-progress');
    var loaded = document.getElementById('stats-loaded');
    var placeholder = document.getElementById('stats-placeholder');
    var results = document.getElementById('stats-results');
    var locale = document.documentElement.lang;
    var numbers = new Intl.NumberFormat(locale);
    var dates = new Intl.DateTimeFormat(locale, {dateStyle: 'medium', timeStyle: 'medium'});
    var shortDate = new Intl.DateTimeFormat(locale, {day: '2-digit', month: '2-digit', timeZone: 'UTC'});
    var daysPerPage = 31;
    var apply = form.querySelector('button');
    var retry = document.getElementById('stats-retry');
    var pending;
    var zone = dates.resolvedOptions().timeZone;

    function localTime(date) {
        return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
    }

    function preset() {
        var value = fields.period.value;
        if (value === 'custom') return [new Date(start.value), new Date(end.value)];
        var to = new Date();
        to.setMilliseconds(0);
        var from = new Date(to);
        if (value === 'minute' || value === 'hour') {
            from.setTime(to.getTime() - (value === 'minute' ? 60000 : 3600000));
        } else {
            if (value === 'yesterday') to.setDate(to.getDate() - 1);
            to.setHours(23, 59, 59, 0);
            from.setDate(from.getDate() - (value === 'yesterday' ? 1 : Number(value) - 1));
            from.setHours(0, 0, 0, 0);
        }
        start.value = localTime(from);
        end.value = localTime(to);
        return [from, to];
    }

    function clearError() {
        error.textContent = '';
        retry.hidden = true;
        start.removeAttribute('aria-invalid');
        end.removeAttribute('aria-invalid');
    }

    function invalid(input, message) {
        error.textContent = message;
        input.setAttribute('aria-invalid', 'true');
        input.focus();
        return false;
    }

    function matchesLocalTime(input, date) {
        // A clock change may silently turn a nonexistent 02:30 into 03:30.
        return Number.isFinite(date.getTime()) && localTime(date) ===
            (input.value.length === 16 ? input.value + ':00' : input.value);
    }

    function validate(from, to) {
        if (!matchesLocalTime(start, from)) return invalid(start, labels.invalid);
        if (!matchesLocalTime(end, to)) return invalid(end, labels.invalid);
        var span = to - from;
        var message = span < 0 ? labels.reversed : span > Number(labels.limit) * 86400000 ? labels.long : '';
        return !message || invalid(end, message);
    }

    function cell(row, type, text, scope) {
        var element = document.createElement(type);
        element.textContent = text;
        if (scope) element.scope = scope;
        row.appendChild(element);
        return element;
    }

    function dayHeading(row, date, singleYear) {
        var heading = cell(row, 'th', '', 'row');
        var time = cell(heading, 'time', singleYear ? '' : date);
        time.dateTime = date;
        if (!singleYear) return;

        // Shorten only within one year. The range and accessible name keep the full date.
        heading.setAttribute('aria-label', date);
        time.title = date;
        cell(time, 'span', date).className = 'stats-full-date';
        cell(time, 'span', shortDate.format(Date.parse(date))).className = 'stats-short-date';
    }

    function daily(id, data) {
        var table = document.getElementById(id);
        var section = table.closest('section');
        var select = section.querySelector('select');
        // Compare the same columns across pages. Suppress only categories empty for the entire range.
        var columns = data.datasets.filter(function (series) { return series.data.some(Boolean); });
        select.replaceChildren();
        select.parentElement.hidden = !columns.length || data.labels.length <= daysPerPage;
        table.parentElement.hidden = !columns.length;
        table.parentElement.scrollLeft = 0;
        section.querySelector('.stats-empty').hidden = Boolean(columns.length);
        table.tHead.replaceChildren();
        table.tBodies[0].replaceChildren();
        if (!columns.length) {
            select.onchange = null;
            return;
        }
        var totals = data.labels.map(function (_, index) {
            return columns.reduce(function (total, series) {
                return series.code === 'PROBLEMS' ? total : total + series.data[index];
            }, 0);
        });
        var peak = Math.max.apply(null, totals);
        var singleYear = data.labels[0].slice(0, 4) === data.labels[data.labels.length - 1].slice(0, 4);
        var head = document.createElement('tr');
        cell(head, 'th', labels.date, 'col');
        cell(head, 'th', id === 'by-day' ? labels.total : labels.attempts, 'col');
        columns.forEach(function (series) { cell(head, 'th', series.label, 'col'); });
        table.tHead.replaceChildren(head);

        function showPage(first) {
            var rows = document.createDocumentFragment();
            var until = Math.min(first + daysPerPage, data.labels.length);
            for (var index = first; index < until; index++) {
                var row = document.createElement('tr');
                dayHeading(row, data.labels[index], singleYear);
                var total = cell(row, 'td', numbers.format(totals[index]));
                if (peak) addMeter(total, totals[index], peak);
                columns.forEach(function (series) {
                    var count = series.data[index];
                    var value = cell(row, 'td', numbers.format(count));
                    if (!count) value.className = 'stats-zero';
                });
                rows.appendChild(row);
            }
            table.tBodies[0].replaceChildren(rows);
        }

        for (var i = 0; i < data.labels.length; i += daysPerPage) {
            var last = Math.min(i + daysPerPage, data.labels.length) - 1;
            select.add(new Option(data.labels[i] + ' – ' + data.labels[last], i));
        }
        select.onchange = function () {
            showPage(Number(select.value));
            registerScrollRegions(section);
        };
        showPage(0);
    }

    function addMeter(cell, count, maximum) {
        var meter = document.createElement('meter');
        meter.max = maximum;
        meter.value = count;
        meter.setAttribute('aria-hidden', 'true');
        cell.prepend(meter);
    }

    function breakdown(id, data) {
        var list = document.getElementById(id);
        var counts = data.datasets[0].data;
        var total = sum(counts);
        list.replaceChildren();
        if (!total) {
            var empty = document.createElement('div');
            cell(empty, 'dt', labels.empty);
            cell(empty, 'dd', '0');
            list.appendChild(empty);
            return;
        }
        data.labels.forEach(function (label, index) {
            var row = document.createElement('div');
            cell(row, 'dt', label);
            var value = cell(row, 'dd', numbers.format(counts[index]));
            addMeter(value, counts[index], total);
            list.appendChild(row);
        });
        var footer = document.createElement('div');
        cell(footer, 'dt', labels.total);
        cell(footer, 'dd', numbers.format(total));
        list.appendChild(footer);
    }

    function validSeries(series, daily) {
        return series && Array.isArray(series.labels) && series.labels.every(function (label) {
            return typeof label === 'string' && label.trim();
        }) && Array.isArray(series.datasets) && (daily ? series.datasets.length > 0 : series.datasets.length === 1) &&
            series.datasets.every(function (dataset) {
                return dataset && (!daily || (typeof dataset.label === 'string' && dataset.label.trim())) &&
                    Array.isArray(dataset.data) && dataset.data.length === series.labels.length &&
                    dataset.data.every(function (count) { return Number.isSafeInteger(count) && count >= 0; });
            });
    }

    function sum(counts) {
        return counts.reduce(function (total, count) { return total + count; }, 0);
    }

    function validReport(data, from, to) {
        if (!data || !validSeries(data.by_day, true) || !validSeries(data.org_by_day, true) ||
                !validSeries(data.by_language) || !validSeries(data.result) || !validSeries(data.queue_time)) return false;

        var days = data.by_day;
        var organizations = data.org_by_day;
        var first = Date.parse(localTime(from).slice(0, 10));
        var last = Date.parse(localTime(to).slice(0, 10));
        if (days.labels.length !== (last - first) / 86400000 + 1 || days.labels.length !== organizations.labels.length ||
                !days.labels.every(function (label, index) {
                    return label === new Date(first + index * 86400000).toISOString().slice(0, 10) &&
                        label === organizations.labels[index];
                })) return false;

        var codes = ['AC', 'PA', 'WA', 'TLE', 'CE', 'ERR', 'OTHER', 'PENDING'];
        var groups = data.result.groups;
        if (!Array.isArray(groups) || groups.length !== data.result.labels.length ||
                !groups.every(function (code) { return codes.includes(code); }) ||
                days.datasets.length !== codes.length || organizations.datasets.length !== codes.length + 1 ||
                organizations.datasets[0].code !== 'PROBLEMS') return false;

        var counts = data.result.datasets[0].data;
        var total = sum(counts);
        return Number.isSafeInteger(total) && total === sum(data.by_language.datasets[0].data) &&
            data.queue_time.labels.length === 10 && sum(data.queue_time.datasets[0].data) <= total &&
            codes.every(function (code, index) {
                var series = days.datasets[index];
                var subset = organizations.datasets[index + 1];
                var reported = sum(counts.filter(function (_, i) { return groups[i] === code; }));
                return series.code === code && subset.code === code && series.label === subset.label &&
                    sum(series.data) === reported &&
                    subset.data.every(function (count, i) { return count <= series.data[i]; });
            });
    }

    function render(data) {
        daily('by-day', data.by_day);
        daily('org-by-day', data.org_by_day);
        breakdown('by-language', data.by_language);
        breakdown('result', data.result);
        breakdown('queue-time', data.queue_time);
        results.hidden = false;
        registerScrollRegions(results);
    }

    function finishRequest() {
        pending = null;
        placeholder.hidden = true;
        progress.textContent = '';
        form.removeAttribute('aria-busy');
        apply.removeAttribute('aria-disabled');
    }

    function cancelRequest() {
        if (!pending) return;
        var request = pending;
        finishRequest();
        request.abort();
    }

    function failed() {
        error.textContent = navigator.onLine ? labels.error : labels.offline;
        retry.hidden = false;
    }

    function requestStats(event) {
        event.preventDefault();
        if (pending) return;
        if (document.activeElement === retry) apply.focus();
        clearError();
        progress.textContent = '';
        var interval = preset();
        var from = interval[0];
        var to = interval[1];
        if (!validate(from, to)) return;
        if (!navigator.onLine) return failed();
        // Include the entire last second, down to the database's microsecond precision.
        var endDate = to.toISOString();
        if (to - from < Number(labels.limit) * 86400000) endDate = endDate.replace('.000Z', '.999999Z');
        form.setAttribute('aria-busy', 'true');
        apply.setAttribute('aria-disabled', 'true');
        progress.textContent = labels.loading;
        placeholder.hidden = !results.hidden;
        var request = $.ajax({
            url: form.action,
            method: 'POST',
            dataType: 'json',
            timeout: 30000,
            data: {
                csrfmiddlewaretoken: fields.csrfmiddlewaretoken.value,
                start_date: from.toISOString(),
                end_date: endDate,
                timezone: zone,
                utc_offset: -from.getTimezoneOffset()
            }
        });
        pending = request;
        request.done(function (data) {
            if (request !== pending) return;
            if (!validReport(data, from, to)) return failed();
            render(data);
            loaded.textContent = dates.format(from) + ' – ' + dates.format(to) + (zone ? ' · ' + zone : '');
        }).fail(function () {
            if (request === pending) failed();
        }).always(function () {
            if (request === pending) finishRequest();
        });
    }

    function edited(event) {
        cancelRequest();
        clearError();
        if (event.target === fields.period) preset();
        else fields.period.value = 'custom';
        progress.textContent = results.hidden ? '' : labels.edited;
    }

    fields.period.addEventListener('change', edited);
    start.addEventListener('input', edited);
    end.addEventListener('input', edited);
    window.addEventListener('offline', function () {
        if (!pending) return;
        cancelRequest();
        failed();
    });
    window.addEventListener('pagehide', cancelRequest);
    form.addEventListener('submit', requestStats);
    form.hidden = false;
    preset();
    form.requestSubmit();
})();
