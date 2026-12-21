// The contents and fragment links work as a linear document without JavaScript.
(function () {
    'use strict';

    function enhanceTabs(list) {
        var tabs = Array.from(list.querySelectorAll('a'));
        var panels = tabs.map(function (tab) { return document.getElementById(tab.hash.slice(1)); });
        if (!tabs.length || panels.some(function (panel) { return !panel; })) return;
        var key = tabs[0].id;

        function select(index, remember) {
            tabs.forEach(function (tab, position) {
                var selected = position === index;
                tab.setAttribute('aria-selected', String(selected));
                tab.tabIndex = selected ? 0 : -1;
                panels[position].hidden = !selected;
            });
            if (remember) {
                var state = Object.assign({}, history.state);
                state[key] = panels[index].id;
                var linked = tabs.some(function (tab) { return tab.hash === location.hash; });
                history.replaceState(state, '', linked ? tabs[index].hash : location.href);
            }
        }

        list.setAttribute('role', 'tablist');
        tabs.forEach(function (tab, index) {
            tab.setAttribute('role', 'tab');
            tab.setAttribute('aria-controls', panels[index].id);
            panels[index].setAttribute('role', 'tabpanel');
            tab.addEventListener('click', function (event) {
                if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                event.preventDefault();
                select(index, true);
            });
            tab.addEventListener('keydown', function (event) {
                var next;
                switch (event.key) {
                    case 'ArrowRight': next = (index + 1) % tabs.length; break;
                    case 'ArrowLeft': next = (index + tabs.length - 1) % tabs.length; break;
                    case 'Home': next = 0; break;
                    case 'End': next = tabs.length - 1; break;
                    case ' ': next = index; break;
                    default: return;
                }
                event.preventDefault();
                select(next, true);
                tabs[next].focus();
            });
        });
        function restore() {
            var linked = tabs.findIndex(function (tab) { return tab.hash === location.hash; });
            var saved = panels.findIndex(function (panel) { return panel.id === history.state?.[key]; });
            select(linked >= 0 ? linked : Math.max(0, saved));
        }
        restore();
        window.addEventListener('hashchange', restore);
        window.addEventListener('pageshow', restore);
    }

    // Back may reload a bare URL after the other feed has changed the session preference.
    var feed = document.querySelector('.blog-content .tabs');
    var current = feed?.querySelector('[aria-current=page]');
    if (current && !new URLSearchParams(location.search).has('show_all_blogs')) {
        feed.querySelector('ul').addEventListener('click', function (event) {
            if (!event.target.closest('.tab a')) return;
            var here = new URL(location.href);
            here.searchParams.set('show_all_blogs', new URL(current.href).searchParams.get('show_all_blogs'));
            history.replaceState(history.state, '', here);
        });
    }

    document.querySelectorAll('[data-tabs]').forEach(enhanceTabs);
    if (window.count_down) $('.home-schedule .time-remaining').each(function () { count_down($(this)); });
})();
