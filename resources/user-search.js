(function () {
    'use strict';

    var region = document.querySelector('[data-rankings]');
    var form = document.getElementById('user-search');
    var feedback = document.getElementById('search-feedback');
    var reveal = document.getElementById('reveal-participant');
    var mine = document.querySelector('[data-my-handle]');
    var local = form && form.hasAttribute('data-local');
    var member = region && form && !local;
    var input = form && form.elements.handle;
    var rows = function () { return Array.from(region.querySelectorAll('tr[id^="user-"]')); };
    var username = function (row) { return row.id.slice(5); };

    function findRow(handle) {
        var row = document.getElementById('user-' + handle);
        if (row && row.matches('tr') && region.contains(row)) return row;
        var term = handle.toLowerCase();
        return rows().find(function (item) { return username(item).toLowerCase() === term; });
    }

    function fragmentHandle() {
        var match = /^#(?:!|user-)(.+)$/.exec(location.hash);
        if (!match) return '';
        try { return decodeURIComponent(match[1]); } catch (error) { return ''; }
    }

    function clearHighlight() {
        region.querySelectorAll('tr.highlight').forEach(function (row) { row.classList.remove('highlight'); });
    }

    function rankingAddress(hash) {
        var url = new URL(location.href);
        if (member) {
            ['missing', 'return_page', 'handle', 'search'].forEach(function (key) { url.searchParams.delete(key); });
        }
        url.hash = hash;
        if (url.href !== location.href) history.replaceState(history.state, '', url);
    }

    function memberNavigation() {
        var clear = region.querySelector('[data-clear-rank]');
        var related = document.querySelector('[data-other-board]');
        var details = document.querySelector('.rank-details');
        // replaceState can leave the original :target styled after clearing the selection.
        region.querySelector('table').classList.add('rank-ready');
        var sorts = Array.from(region.querySelectorAll('thead a'), function (link) {
            return {link: link, href: link.getAttribute('href'), order: new URL(link.href).searchParams.get('order')};
        });

        function lookup(path, handle, order) {
            var url = new URL(path, location.href);
            url.searchParams.set('handle', handle);
            if (order) url.searchParams.set('order', order);
            url.searchParams.set('return_page', order ? form.elements.return_page.value : '1');
            return url.href;
        }

        function select(handle) {
            clear.hidden = !handle;
            clear.querySelector('span').textContent = handle;
            clear.setAttribute('aria-label', clear.title + ' ' + handle);
            sorts.forEach(function (sort) {
                sort.link.href = handle ? lookup(form.action, handle, sort.order) : sort.href;
                if (handle) sort.link.setAttribute('aria-describedby', 'selected-handle');
                else sort.link.removeAttribute('aria-describedby');
            });
            if (related) {
                related.hidden = !handle;
                related.querySelector('strong').textContent = handle;
                if (handle) related.href = lookup(related.dataset.otherBoard, handle);
                else related.removeAttribute('href');
            }
        }

        function reset() {
            clearHighlight();
            select('');
            rankingAddress('');
        }

        function guardLookup(event) {
            if (navigator.onLine || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            feedback.textContent = feedback.dataset.offline;
            input.focus();
        }

        if (region.querySelector('td.member-details > div > *')) {
            var toggle = details.querySelector('input');
            var key = 'sqrtoj.rankDetails';
            try { toggle.checked = sessionStorage.getItem(key) !== 'hide'; } catch (error) { /* Optional. */ }
            details.hidden = false;
            region.classList.toggle('hide-details', !toggle.checked);
            toggle.addEventListener('change', function () {
                region.classList.toggle('hide-details', !toggle.checked);
                try { sessionStorage.setItem(key, toggle.checked ? 'show' : 'hide'); } catch (error) { /* Optional. */ }
            });
        }
        sorts.forEach(function (sort) { sort.link.addEventListener('click', guardLookup); });
        if (related) related.addEventListener('click', guardLookup);
        document.querySelector('.my-rank:not([href^="#"])')?.addEventListener('click', guardLookup);
        clear.addEventListener('click', function () {
            reset();
            clearFeedback();
            input.value = '';
            input.focus();
        });
        input.addEventListener('input', function () {
            if (!clear.hidden || location.hash || input.hasAttribute('aria-invalid') || input.defaultValue) reset();
        });
        return select;
    }

    function showParticipant(handle, focus) {
        clearHighlight();
        var row = findRow(handle);
        if (member) {
            stopLookup();
            clearFeedback();
            input.list?.replaceChildren();
            input.value = row ? username(row) : handle;
            selectMember(row ? username(row) : '');
            if (!row) {
                feedback.textContent = form.dataset.moved;
                input.focus();
                return;
            }
        } else if (local) {
            if (focus) {
                clearFeedback();
                input.value = row ? username(row) : handle;
            }
            if (!row || row.hidden) {
                if (fragmentHandle()) history.replaceState(history.state, '', location.pathname + location.search);
                if (form.hidden || !focus && input.value.toLowerCase() !== handle.toLowerCase()) return;
                feedback.textContent = row ? form.dataset.filtered : form.dataset.missing;
                if (row) {
                    reveal.dataset.row = row.id;
                    reveal.hidden = false;
                } else {
                    input.setAttribute('aria-invalid', 'true');
                }
                if (focus) (row ? reveal : input).focus();
                return;
            }
        }
        if (!row || row.hidden) return;
        var hash = (local ? '#!' : '#user-') + encodeURIComponent(username(row));
        rankingAddress(hash);
        row.classList.add('highlight');
        if (!focus) return;
        var link = row.querySelector('.user-name a, .user-name .wrap-name');
        if (!link) row.tabIndex = -1;
        var target = link || row;
        target.focus({preventScroll: true});
        region.scrollLeft = 0;
        // Firefox can scroll the search field back into view at the end of Enter.
        requestAnimationFrame(function () {
            if (document.activeElement === target) {
                target.scrollIntoView({block: 'center', inline: 'nearest', behavior: 'instant'});
            }
        });
    }

    function jump() {
        var handle = fragmentHandle();
        if (handle) showParticipant(handle, true);
        else if (!member || location.hash !== '#search-handle') {
            clearHighlight();
            if (member) {
                selectMember('');
                clearFeedback();
                input.value = input.defaultValue;
            }
        }
    }

    function setScrollable() {
        if (region.scrollWidth > region.clientWidth || region.scrollHeight > region.clientHeight) region.tabIndex = 0;
        else if (document.activeElement === region) region.tabIndex = -1;
        else region.removeAttribute('tabindex');
    }
    var selectMember = member && memberNavigation();
    if (region) {
        if (window.ResizeObserver) new ResizeObserver(setScrollable).observe(region);
        region.addEventListener('ranking:updated', setScrollable);
        setScrollable();
        window.addEventListener('hashchange', jump);
        // Native fragment navigation runs after deferred scripts and can reset focus.
        window.addEventListener('pageshow', function (event) {
            if (!event.persisted && (!member || fragmentHandle())) requestAnimationFrame(jump);
        });
    }
    if (!form) return;
    var timer;
    var request;

    function stopLookup() {
        clearTimeout(timer);
        if (request) request.abort();
    }

    function clearFeedback() {
        feedback.textContent = '';
        if (reveal) reveal.hidden = true;
        input.removeAttribute('aria-invalid');
    }

    function suggest(term) {
        if (input.value.trim() !== term) return;
        if (!navigator.onLine) {
            feedback.textContent = feedback.dataset.offline;
            return;
        }
        input.setAttribute('aria-busy', 'true');
        request = $.ajax({
            url: form.dataset.url, data: {term: term}, dataType: 'json', timeout: 8000
        }).done(function (data) {
            if (input.value.trim() !== term) return;
            if (!Array.isArray(data?.results) || !data.results.every(function (user) {
                return typeof user?.id === 'string' && user.id && typeof user.text === 'string';
            })) {
                feedback.textContent = feedback.dataset.unavailable;
                return;
            }
            data.results.forEach(function (user) {
                input.list.append(new Option(user.text, user.id));
            });
        }).fail(function (_, status) {
            if (status !== 'abort' && input.value.trim() === term) {
                feedback.textContent = navigator.onLine ? feedback.dataset.unavailable : feedback.dataset.offline;
            }
        }).always(function () {
            request = null;
            input.removeAttribute('aria-busy');
        });
    }

    if (local) {
        function updateParticipants(event) {
            var empty = Boolean(region.querySelector('[data-ranking-empty]'));
            form.hidden = empty;
            if (empty) clearFeedback();
            if (input.list) input.list.replaceChildren();
            if (mine) {
                var own = findRow(mine.dataset.myHandle);
                var rank = own?.querySelector('.rank-cell');
                var position = rank?.firstChild?.textContent.trim();
                mine.hidden = !position || own.hidden || !/^\d+$/.test(position);
                if (!mine.hidden) mine.querySelector('span').textContent = '#' + position;
            }
            if (!reveal.hidden) {
                var match = document.getElementById(reveal.dataset.row);
                if (!match || !match.hidden) {
                    if (document.activeElement === reveal) input.focus();
                    clearFeedback();
                }
            }
            var handle = fragmentHandle();
            if (event && handle) showParticipant(handle, false);
        }
        region.addEventListener('ranking:updated', updateParticipants);
        if (mine) mine.addEventListener('click', function () { showParticipant(mine.dataset.myHandle, true); });
        reveal.addEventListener('click', function () {
            var handle = input.value;
            region.dispatchEvent(new Event('ranking:clear-filter'));
            showParticipant(handle, true);
        });
        updateParticipants();
    } else {
        window.addEventListener('pagehide', stopLookup);
        window.addEventListener('offline', function () {
            stopLookup();
            if (input.value && document.activeElement === input) feedback.textContent = feedback.dataset.offline;
        });
        window.addEventListener('online', function () {
            if (feedback.textContent === feedback.dataset.offline) clearFeedback();
        });
    }
    function updateSuggestions(event) {
        var term = input.value.trim();
        clearFeedback();
        stopLookup();
        if (!input.list) return;
        input.list.replaceChildren();
        if (!term || event.isComposing) return;
        if (local) {
            rows().filter(function (row) {
                return !row.hidden && username(row).toLowerCase().includes(term.toLowerCase());
            }).slice(0, 20).forEach(function (row) {
                input.list.append(new Option(username(row), username(row)));
            });
            return;
        }
        timer = setTimeout(function () { suggest(term); }, 250);
    }
    input.addEventListener('input', updateSuggestions);
    input.addEventListener('compositionend', updateSuggestions);

    form.addEventListener('submit', function (event) {
        stopLookup();
        input.value = input.value.trim();
        if (!input.value) {
            event.preventDefault();
            input.reportValidity();
            return;
        }
        if (!local) {
            if (!navigator.onLine) {
                event.preventDefault();
                feedback.textContent = feedback.dataset.offline;
                input.focus();
            }
            return;
        }
        event.preventDefault();
        showParticipant(input.value, true);
    });
})();
