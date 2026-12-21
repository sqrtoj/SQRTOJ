document.addEventListener('DOMContentLoaded', function () {
    var toggle = document.getElementById('theme-toggle');
    if (!toggle) return;
    var root = document.documentElement;
    var preference = root.dataset.defaultTheme;
    var scheme = window.matchMedia('(prefers-color-scheme: dark)');

    function resolve(mode) {
        return mode === 'auto' ? (scheme.matches ? 'dark' : 'light') : mode;
    }

    function updateToggle() {
        var next = resolve(root.dataset.theme) === 'dark' ? 'light' : 'dark';
        toggle.dataset.next = next;
        toggle.title = toggle.dataset[next];
        toggle.setAttribute('aria-label', toggle.title);
    }

    toggle.addEventListener('click', function () {
        var next = toggle.dataset.next;
        root.dataset.theme = next === resolve(preference) ? preference : next;
        updateToggle();
        try {
            if (root.dataset.theme === preference) localStorage.removeItem(root.dataset.themeKey);
            else localStorage.setItem(root.dataset.themeKey, preference + ':' + next);
        } catch (error) { /* Keep the switch working when storage is unavailable. */ }
    });
    function applySavedTheme(value) {
        if (value === null) root.dataset.theme = preference;
        else if (value === preference + ':dark') root.dataset.theme = 'dark';
        else if (value === preference + ':light') root.dataset.theme = 'light';
        updateToggle();
    }
    window.addEventListener('storage', function (event) {
        if (event.key === null || event.key === root.dataset.themeKey) applySavedTheme(event.newValue);
    });
    window.addEventListener('pageshow', function (event) {
        if (!event.persisted) return;
        try {
            applySavedTheme(localStorage.getItem(root.dataset.themeKey));
        } catch (error) { /* Preserve this page's current theme. */ }
    });
    scheme.addEventListener('change', updateToggle);
    updateToggle();
    toggle.hidden = false;
});

document.addEventListener('DOMContentLoaded', function () {
    var root = document.documentElement;
    var key = root.dataset.densityKey;
    if (!key) return;
    var selector = document.getElementById('compact-toggle');

    function apply(value) {
        if (value === 'compact' || value === 'super-compact') root.dataset.compact = value;
        else delete root.dataset.compact;
        if (selector) {
            selector.value = root.dataset.compact || 'default';
            selector.title = selector.labels[0].querySelector('span').textContent + ' · ' +
                selector.selectedOptions[0].textContent;
        }
    }

    if (selector) {
        selector.addEventListener('change', function () {
            apply(selector.value);
            try {
                if (selector.value === 'default') localStorage.removeItem(key);
                else localStorage.setItem(key, selector.value);
            } catch (error) { /* The choice still applies to this page. */ }
        });
        apply(root.dataset.compact);
        selector.closest('label').hidden = false;
    }
    window.addEventListener('storage', function (event) {
        if (event.key === null || event.key === key) apply(event.newValue);
    });
    window.addEventListener('pageshow', function (event) {
        if (!event.persisted) return;
        try {
            apply(localStorage.getItem(key));
        } catch (error) { /* Preserve this page's current layout. */ }
    });
});

document.addEventListener('DOMContentLoaded', function () {
    var colors = document.getElementById('result-colors');
    if (!colors) return;
    function restoreColors() {
        try {
            colors.value = localStorage.getItem(colors.dataset.key) === 'verdict' ? 'verdict' : 'score';
        } catch (error) { /* The native selection still works without storage. */ }
    }
    colors.addEventListener('change', function () {
        try {
            if (colors.value === 'verdict') localStorage.setItem(colors.dataset.key, colors.value);
            else localStorage.removeItem(colors.dataset.key);
        } catch (error) { /* Keep the current page's selection. */ }
    });
    window.addEventListener('storage', function (event) {
        if (event.key === null || event.key === colors.dataset.key) restoreColors();
    });
    window.addEventListener('pageshow', restoreColors);
    restoreColors();
});
