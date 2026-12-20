(function () {
    'use strict';

    var picker = document.querySelector('.timezone-picker');
    var select = picker && picker.querySelector('select');
    if (!select) return;
    var zones = new Set(Array.from(select.options, function (option) { return option.value; }));
    zones.delete('');
    var field = select;
    if (picker.hasAttribute('data-detect') && window.Intl) {
        try {
            var local = Intl.DateTimeFormat().resolvedOptions().timeZone;
            if (local === 'Asia/Saigon' && zones.has('Asia/Ho_Chi_Minh')) local = 'Asia/Ho_Chi_Minh';
            if (zones.has(local)) select.value = local;
        } catch (error) {
            // Keep the configured default when time zone detection is unavailable.
        }
    }

    // Keep the server-rendered, grouped select as the fallback.
    if (window.HTMLDataListElement) {
        var list = document.createElement('datalist');
        list.id = 'timezones';
        zones.forEach(function (zone) {
            list.appendChild(new Option(zone.replace(/_/g, ' '), zone));
        });
        field = document.createElement('input');
        field.type = 'text';
        field.autocomplete = 'off';
        field.spellcheck = false;
        field.required = true;
        field.value = picker.hasAttribute('data-entered') ? picker.dataset.entered : select.value;
        ['name', 'id', 'aria-invalid', 'aria-describedby'].forEach(function (name) {
            if (select.hasAttribute(name)) field.setAttribute(name, select.getAttribute(name));
        });
        field.setAttribute('list', list.id);
        select.replaceWith(field, list);
        var error = picker.querySelector('#timezone-invalid');
        var serverError = picker.querySelector('#id_timezone-error');
        function validateZone() {
            field.setCustomValidity(zones.has(field.value) ? '' : error.textContent);
        }
        validateZone();
        field.addEventListener('focus', function () { field.select(); });
        window.addEventListener('pageshow', validateZone);
        field.addEventListener('input', function () {
            validateZone();
            field.removeAttribute('aria-invalid');
            field.removeAttribute('aria-describedby');
            if (serverError) serverError.hidden = true;
            error.hidden = true;
        });
        field.addEventListener('invalid', function () {
            if (serverError) serverError.hidden = true;
            error.hidden = false;
            field.setAttribute('aria-invalid', 'true');
            field.setAttribute('aria-describedby', error.id);
        });
    }

    var details = picker.querySelector('details');
    if (details) setupMap();

    function setupMap() {
        var summary = details.querySelector('summary');
        var map = details.querySelector('.timezone-map');
        var image = map.querySelector('img');
        var loading = details.querySelector('[role=status]');
        var failure = details.querySelector('.timezone-failure');
        var pending;
        var reset;

        function stop() {
            if (!pending) return;
            pending.abort();
            pending = null;
            image.removeAttribute('src');
        }

        function fail() {
            stop();
            loading.hidden = true;
            failure.hidden = false;
        }

        async function loadMap() {
            if (reset) return reset();
            if (pending) return;
            if (!navigator.onLine) return fail();
            failure.hidden = true;
            loading.hidden = false;
            var controller = new AbortController();
            pending = controller;
            var timeout = setTimeout(function () {
                if (pending === controller) fail();
            }, 12000);
            image.src = image.dataset.src;
            try {
                var response = await fetch(details.dataset.zones, {signal: controller.signal});
                if (!response.ok) throw new Error();
                var locations = Object.values((await response.json()).zones).filter(function (entry) {
                    return zones.has(entry?.name) && Number.isFinite(entry.long) && Number.isFinite(entry.lat);
                });
                if (!locations.length) throw new Error();
                await image.decode();
                if (controller.signal.aborted) return;
                reset = enableMap(map, image, locations);
                pending = null;
                loading.hidden = true;
                reset();
            } catch (error) {
                if (!controller.signal.aborted) fail();
            } finally {
                clearTimeout(timeout);
            }
        }

        details.hidden = false;
        details.addEventListener('toggle', function () {
            if (details.open) loadMap();
            else stop();
        });
        details.addEventListener('keydown', function (event) {
            if (event.key !== 'Escape' || !details.open) return;
            details.open = false;
            summary.focus();
        });
        failure.querySelector('button').addEventListener('click', function () {
            summary.focus();
            loadMap();
        });
        window.addEventListener('offline', function () { if (pending) fail(); });
        window.addEventListener('pagehide', function () { if (pending) fail(); });
    }

    function enableMap(map, image, locations) {
        var locationLabel = details.querySelector('#timezone-location');
        var x, y;
        var directions = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1]};

        function pointTo(longitude, latitude) {
            x = Math.min(180, Math.max(-180, longitude));
            y = Math.min(90, Math.max(-90, latitude));
            map.style.setProperty('--map-x', (x + 180) / 3.6 + '%');
            map.style.setProperty('--map-y', (90 - y) / 1.8 + '%');
            function distance(zone) {
                return Math.hypot(x - zone.long, y - zone.lat);
            }
            var nearest = locations.reduce(function (best, zone) {
                return distance(zone) < distance(best) ? zone : best;
            });
            if (locationLabel.textContent !== nearest.name) locationLabel.textContent = nearest.name;
        }

        map.addEventListener('keydown', function (event) {
            var direction = directions[event.key];
            if (!direction) return;
            event.preventDefault();
            var step = event.shiftKey ? 1 : 5;
            pointTo(x + direction[0] * step, y + direction[1] * step);
        });
        map.addEventListener('click', function (event) {
            if (event.detail) {
                var rect = image.getBoundingClientRect();
                pointTo((event.clientX - rect.left) * 360 / rect.width - 180,
                        90 - (event.clientY - rect.top) * 180 / rect.height);
            }
            field.value = locationLabel.textContent;
            field.dispatchEvent(new Event('input', {bubbles: true}));
            field.dispatchEvent(new Event('change', {bubbles: true}));
            details.open = false;
            field.focus();
        });
        function resetPosition() {
            var origin = locations.find(function (zone) { return zone.name === field.value; });
            pointTo(origin?.long ?? 0, origin?.lat ?? 0);
            if (origin) locationLabel.textContent = origin.name;
        }
        field.addEventListener('change', resetPosition);
        map.hidden = false;
        details.querySelector('#timezone-keys').hidden = false;
        return resetPosition;
    }

    var organizations = document.querySelector('.registration-organizations');
    if (organizations) {
        var list = organizations.querySelector('.registration-choices');
        if (list.querySelectorAll('label').length > 10) {
            setupChoiceSearch(organizations.querySelector('input[type=search]'), list, organizations.querySelector('[role=status]'));
        }
    }
})();
