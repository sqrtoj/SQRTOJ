(function () {
    'use strict';
    var form = document.getElementById('ticket-filters');
    var config = form.dataset;
    $(form).find('select').each(function () {
        $(this).select2({
            width: '100%',
            theme: config.selectTheme,
            ajax: {
                url: this.dataset.url,
                delay: 300,
                data: function (params) {
                    return {term: params.term || '', page: params.page || 1};
                },
                processResults: function (data) {
                    return {results: data.results, pagination: {more: data.more}};
                }
            }
        });
    });
    labelSelectFields(form);
    if (!window.event_dispatcher) return;

    var table = document.querySelector('#ticket-list tbody');
    var empty = table.querySelector('.ticket-empty');
    var warning = document.getElementById('ticket-retry');
    var retry = warning.querySelector('button');
    var users = config.users && JSON.parse(config.users);
    var assignees = config.assignees && JSON.parse(config.assignees);
    var own = Number(config.own);
    var onlyOpen = config.onlyOpen === '1';
    var loading = new Map();
    var missing = new Set();
    var notify = setupTicketUpdates();

    function matchesFilters(ticket) {
        if (own && ticket.user !== own && !ticket.assignees.includes(own)) return false;
        if (users && !users.includes(ticket.user)) return false;
        return !assignees || ticket.assignees.some(function (id) { return assignees.includes(id); });
    }

    function updateWarning() {
        if (!missing.size && document.activeElement === retry) {
            var link = table.querySelector('th a') || form.parentNode.querySelector('summary');
            link.focus();
        }
        warning.hidden = !missing.size;
        if (!loading.size) retry.removeAttribute('aria-busy');
    }

    function newTicket(id) {
        if (loading.has(id)) return;
        var request = $.ajax({url: config.url, data: {id: id}, dataType: 'json', timeout: 12000, cache: false});
        loading.set(id, request);
        request.done(function (data) {
            if (typeof data?.open !== 'boolean' || typeof data.row !== 'string') {
                missing.add(id);
                return;
            }
            missing.delete(id);
            if (config.problem && config.problem !== data.problem) return;
            if (onlyOpen && !data.open) return;
            if (document.getElementById('ticket-' + id)) return;
            var fragment = document.createElement('template');
            fragment.innerHTML = data.row;
            var row = fragment.content.firstElementChild;
            if (!row || row.id !== 'ticket-' + id || !row.matches('tr') ||
                    !row.querySelector('.ticket-state') || !row.querySelector('th a')) {
                missing.add(id);
                return;
            }
            if (config.page === '1') {
                var next = Array.from(table.querySelectorAll('tr[id]')).find(function (item) {
                    return Number(item.id.slice('ticket-'.length)) < id;
                });
                table.insertBefore(row, next || empty);
                empty.hidden = true;
            }
            if (data.notification) notify(id, data.notification.title, data.notification.body);
        }).fail(function (error, reason) {
            if (reason === 'abort' || error.status === 403 || error.status === 404) missing.delete(id);
            else missing.add(id);
        }).always(function () {
            loading.delete(id);
            updateWarning();
        });
    }

    retry.addEventListener('click', function () {
        if (!navigator.onLine || retry.hasAttribute('aria-busy')) return;
        retry.setAttribute('aria-busy', 'true');
        missing.forEach(newTicket);
    });
    event_dispatcher.on('tickets', function (ticket) {
        if (!ticket || !Number.isSafeInteger(ticket.id) || ticket.id <= 0 || !Array.isArray(ticket.assignees) ||
                !matchesFilters(ticket)) return;
        var row = document.getElementById('ticket-' + ticket.id);
        if (ticket.type === 'new-ticket') {
            if (!row) newTicket(ticket.id);
            return;
        }
        if (ticket.type !== 'ticket-status' || typeof ticket.open !== 'boolean') return;
        if (!row) {
            var requested = loading.has(ticket.id) || missing.has(ticket.id);
            if (loading.has(ticket.id)) loading.get(ticket.id).abort();
            if (onlyOpen && !ticket.open) {
                missing.delete(ticket.id);
                updateWarning();
            } else if (requested || onlyOpen) newTicket(ticket.id);
            return;
        }
        var state = row.querySelector('.ticket-state');
        var text = ticket.open ? config.open : config.closed;
        if (state.textContent === text) return;
        state.textContent = text;
        if (onlyOpen && !ticket.open) {
            if (row.contains(document.activeElement)) {
                var target = row.nextElementSibling?.querySelector('th a') ||
                    row.previousElementSibling?.querySelector('th a') ||
                    form.parentNode.querySelector('summary');
                target.focus();
            }
            row.remove();
            empty.hidden = Boolean(table.querySelector('tr[id]'));
        }
        var prefix = ticket.open ? config.reopened : config.resolved;
        notify(ticket.id, prefix + row.querySelector('th').textContent.trim());
    });
}());
