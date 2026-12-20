(function () {
    'use strict';
    var panel = document.getElementById('contest-widget');
    var index = panel.querySelector('#widget-index');
    var compose = panel.querySelector('#widget-compose');
    var historyView = panel.querySelector('#widget-history');
    var search = index.querySelector('input');
    var tabs = panel.querySelectorAll('.widget-nav button');
    var pin = panel.querySelector('[data-pin]');
    var refresh = panel.querySelector('[data-refresh]');
    var opener = document.querySelector('.open-contest-widget');
    var popup = new URLSearchParams(location.search).get('sqrtoj_submit_window') === '1';
    var floating = null;
    var lastProblem = null;
    var solution = null;
    var slot = panel.querySelector('#widget-slot');
    var heading = panel.querySelector('#widget-title');

    function showTab(control) {
        tabs.forEach(function (tab) {
            var active = control === tab;
            tab.setAttribute('aria-pressed', String(active));
            panel.querySelector('#' + tab.getAttribute('aria-controls')).hidden = !active;
        });
    }

    async function loadHistory() {
        if (refresh.hasAttribute('aria-disabled')) return;
        refresh.setAttribute('aria-disabled', 'true');
        var message = historyView.querySelector('p');
        var list = historyView.querySelector('ul');
        list.setAttribute('aria-busy', 'true');
        try {
            var reply = await fetchSolutionPage(panel.dataset.history);
            if (!reply.response.ok || reply.response.redirected) throw new Error('Unavailable');
            var page = new DOMParser().parseFromString(reply.html, 'text/html');
            if (!page.getElementById('submissions-table')) throw new Error('Invalid submission history');
            var rows = Array.from(page.querySelectorAll('.submission-row')).slice(0, 12);
            var items = [];
            rows.forEach(function (row) {
                var link = row.querySelector('a[data-status-link]');
                if (!link) return;
                var item = document.createElement('li');
                var anchor = document.createElement('a');
                anchor.target = '_blank';
                anchor.rel = 'noopener';
                anchor.href = link.getAttribute('href');
                var status = document.createElement('strong');
                status.className = 'case-result case-' + row.dataset.outcome;
                status.title = link.dataset.verdict;
                status.textContent = link.querySelector('.status').textContent.trim();
                var score = link.querySelector('.score');
                if (score) status.append(' · ' + score.textContent.trim());
                var name = row.querySelector('.name');
                var identity = document.createElement('span');
                var meta = document.createElement('small');
                meta.textContent = '#' + row.id + ' · ' + row.querySelector('.language').textContent.trim();
                if (link.querySelector('small')) meta.append(' · ' + link.querySelector('small').textContent);
                if (name) identity.textContent = name.textContent.trim();
                identity.append(meta);
                anchor.append(identity, status);
                item.appendChild(anchor);
                items.push(item);
            });
            var focused = list.querySelector('a:focus');
            list.replaceChildren.apply(list, items);
            if (focused) {
                var replacement = Array.from(list.querySelectorAll('a')).find(function (link) {
                    return link.href === focused.href;
                });
                (replacement || refresh).focus({preventScroll: true});
            }
            message.textContent = items.length ? '' : panel.dataset.empty;
        } catch (error) {
            message.textContent = panel.dataset.error;
        } finally {
            list.removeAttribute('aria-busy');
            refresh.removeAttribute('aria-disabled');
        }
    }

    function goBack() {
        if (solution && !solution.canClose()) return;
        solution = null;
        slot.replaceChildren();
        compose.hidden = true;
        index.hidden = false;
        if (lastProblem) lastProblem.focus();
    }

    function showReceipt(url, id) {
        var receipt = document.createElement('a');
        receipt.textContent = panel.dataset.submitted + ' #' + id;
        receipt.className = 'button';
        receipt.href = url;
        receipt.target = '_blank';
        receipt.rel = 'noopener';
        slot.replaceChildren(receipt);
        receipt.focus();
    }

    function openForm(link) {
        lastProblem = link;
        index.hidden = true;
        compose.hidden = false;
        compose.querySelector('h2').textContent = link.querySelector('span').textContent;
        compose.querySelector('[data-full]').href = link.href;
        compose.querySelector('button').focus();
        // A detached slot ignores a late response after Back or another choice.
        var current = document.createElement('div');
        current.id = 'floating-solution';
        slot.replaceChildren(current);
        mountSolutionForm(current, link.href, panel.querySelector('template'), function (loaded) {
            solution = loaded;
        }, showReceipt);
    }

    function restore() {
        floating = null;
        document.body.appendChild(panel);
        if (!popup) {
            panel.removeAttribute('role');
            heading.removeAttribute('aria-level');
        }
        panel.hidden = !popup;
        if (popup) pin.focus();
        else opener.focus();
    }

    async function openFloating(event) {
        if (!window.documentPictureInPicture) return;
        event.preventDefault();
        if (floating) return floating.focus();
        try {
            var win = await window.documentPictureInPicture.requestWindow({width: 400, height: 600});
            floating = win;
            copySolutionStyles(win.document);
            win.document.body.appendChild(panel);
            panel.setAttribute('role', 'main');
            heading.setAttribute('aria-level', '1');
            panel.hidden = false;
            if (!historyView.hidden) refresh.focus();
            else if (!compose.hidden) compose.querySelector('[data-back]').focus();
            else search.focus();
            win.addEventListener('pagehide', restore, {once: true});
            win.addEventListener('keydown', function (key) {
                if (key.key === 'Escape') win.close();
            });
        } catch (error) {
            if (popup) pin.hidden = true;
            else window.open(opener.href, 'sqrtoj-submit-window', 'popup,width=400,height=600,noopener');
        }
    }

    if (popup) {
        document.documentElement.classList.add('widget-popup');
        panel.setAttribute('role', 'main');
        heading.setAttribute('aria-level', '1');
        panel.hidden = false;
        search.focus();
    }
    pin.hidden = !popup || !window.documentPictureInPicture;
    pin.addEventListener('click', openFloating);
    opener.addEventListener('click', openFloating);
    tabs.forEach(function (tab) {
        tab.addEventListener('click', function () {
            showTab(tab);
            if (!historyView.hidden) loadHistory();
        });
    });
    refresh.addEventListener('click', loadHistory);
    search.addEventListener('input', function () {
        var query = search.value.trim().toLowerCase();
        var found = false;
        index.querySelectorAll('a').forEach(function (link) {
            var match = (link.textContent + ' ' + link.dataset.code).toLowerCase().includes(query);
            link.parentElement.hidden = !match;
            found = found || match;
        });
        index.querySelector('p').hidden = found;
    });
    index.querySelectorAll('a').forEach(function (link) {
        link.addEventListener('click', function (event) {
            if (event.ctrlKey || event.metaKey || event.shiftKey) return;
            event.preventDefault();
            openForm(link);
        });
    });
    compose.querySelector('[data-back]').addEventListener('click', goBack);
    window.addEventListener('beforeunload', function (event) {
        if (!solution || !solution.dirty()) return;
        event.preventDefault();
        event.returnValue = '';
    });
})();
