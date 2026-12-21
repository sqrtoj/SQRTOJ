(function () {
    'use strict';

    var region = document.querySelector('[data-rankings]');
    var form = document.getElementById('user-search');
    var feedback = document.getElementById('search-feedback');
    var reveal = document.getElementById('reveal-participant');
    var mine = document.querySelector('[data-my-handle]');
    var local = form && form.hasAttribute('data-local');
    var rows = function () { return Array.from(region.querySelectorAll('tr[id^="user-"]')); };
    var username = function (row) { return row.id.slice(5); };

    function findRow(handle) {
        var row = document.getElementById('user-' + handle);
        if (row && region.contains(row)) return row;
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

    function showParticipant(handle, focus) {
        clearHighlight();
        var row = findRow(handle);
        if (local) {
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
        if (hash !== location.hash) history.replaceState(history.state, '', hash);
        row.classList.add('highlight');
        if (!focus) return;
        var link = row.querySelector('.user-name a, .user-name .wrap-name');
        if (!link) row.tabIndex = -1;
        (link || row).scrollIntoView({block: 'center', inline: 'nearest'});
        region.scrollLeft = 0;
        (link || row).focus({preventScroll: true});
    }

    function jump() {
        var handle = fragmentHandle();
        if (handle) showParticipant(handle, true);
        else clearHighlight();
    }

    function setScrollable() {
        if (region.scrollWidth > region.clientWidth || region.scrollHeight > region.clientHeight) region.tabIndex = 0;
        else if (document.activeElement === region) region.tabIndex = -1;
        else region.removeAttribute('tabindex');
    }
    if (region) {
        if (window.ResizeObserver) new ResizeObserver(setScrollable).observe(region);
        region.addEventListener('ranking:updated', setScrollable);
        setScrollable();
        window.addEventListener('hashchange', jump);
        // Native fragment navigation runs after deferred scripts and can reset focus.
        window.addEventListener('pageshow', function (event) {
            if (!event.persisted) requestAnimationFrame(jump);
        });
    }
    if (!form) return;
    var input = form.elements.handle;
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
            form.closest('.ranking-toolbar').hidden = empty;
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
