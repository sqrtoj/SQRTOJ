(function () {
    'use strict';

    var banner = document.getElementById('contest-updates');
    if (!banner || !window.event_dispatcher) return;
    var panel = banner.querySelector('details');
    var summary = panel.querySelector('summary');
    var list = panel.querySelector('ol');
    var status = document.getElementById('contest-update-status');
    var previous;

    event_dispatcher.auto_reconnect = true;
    event_dispatcher.on(banner.dataset.channel, function (data) {
        if (!data || typeof data.title !== 'string' || typeof data.message !== 'string' ||
                !data.title.trim() || !data.message.trim()) return;
        var item = document.createElement('li');
        var title = document.createElement('strong');
        var body = document.createElement('p');
        title.textContent = data.title;
        body.textContent = data.message;
        item.append(title, body);
        list.prepend(item);
        if (list.childElementCount > 5) list.lastElementChild.remove();
        summary.querySelector('strong').textContent = data.title;
        banner.hidden = false;
        status.textContent = banner.getAttribute('aria-label') + ' · ' + data.title;
    });

    banner.addEventListener('focusin', function (event) {
        if (!banner.contains(event.relatedTarget)) previous = event.relatedTarget;
    });
    banner.querySelector('button').addEventListener('click', function () {
        panel.open = false;
        banner.hidden = true;
        status.textContent = '';
        if (previous && previous.isConnected && previous.offsetWidth) previous.focus();
        else document.querySelector('#contest-info a').focus();
    });
    banner.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && panel.open) {
            panel.open = false;
            summary.focus();
        }
    });
    function closeOutside(event) {
        if (panel.open && !banner.contains(event.target)) panel.open = false;
    }
    document.addEventListener('focusin', closeOutside);
    document.addEventListener('click', closeOutside);
}());
