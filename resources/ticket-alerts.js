// Desktop alerts are optional. Live ticket reads must work even if the browser
// denies permission, has no Notification constructor or blocks device storage.
function setupTicketUpdates() {
    var connection = document.querySelector('.ticket-disconnected');
    event_dispatcher.auto_reconnect = true;
    event_dispatcher.onconnectionchange(function (connected) {
        connection.hidden = connected || !navigator.onLine;
    });

    var check = document.getElementById('notification');
    var status = document.getElementById('notification-status');
    var key = 'sqrtoj.ticket-alerts.' + window.user.id;
    var enabled = false;
    var unavailable = false;

    function sync(message) {
        try {
            enabled = !unavailable && Notification.permission === 'granted' && localStorage.getItem(key) === 'true';
        } catch (error) {
            enabled = false;
            unavailable = true;
        }
        if (!check) return;
        check.checked = enabled;
        check.disabled = unavailable || Notification.permission === 'denied';
        status.textContent = unavailable ? status.dataset.unavailable :
            (check.disabled ? status.dataset.denied : message || '');
    }

    function notify(id, title, body) {
        if (!enabled || Notification.permission !== 'granted') return;
        try {
            // Coalesce a status change received by both an open ticket and its list.
            var alert = new Notification(title, {body: body || '', tag: key + '.' + id, icon: '/logo.png'});
            setTimeout(function () { alert.close(); }, 5000);
        } catch (error) {
            unavailable = true;
            // Some browsers expose Notification but refuse to construct one.
            try { localStorage.removeItem(key); } catch (ignored) {}
            sync();
        }
    }

    async function toggle() {
        if (check.getAttribute('aria-busy')) {
            check.checked = enabled;
            return;
        }
        check.setAttribute('aria-busy', 'true');
        var selected = check.checked;
        var message = '';
        try {
            if (selected && Notification.permission !== 'granted') {
                var permission = await Notification.requestPermission();
                selected = permission === 'granted';
                if (!selected) message = status.dataset.cancelled;
            }
            if (selected) localStorage.setItem(key, 'true');
            else localStorage.removeItem(key);
        } catch (error) {
            unavailable = true;
        }
        check.removeAttribute('aria-busy');
        sync(message);
        if (enabled) notify('enabled', status.dataset.enabled);
    }

    if (typeof window.Notification !== 'function') return notify;
    if (check) {
        check.closest('label').hidden = false;
        check.addEventListener('change', toggle);
    }
    sync();
    window.addEventListener('storage', function (event) {
        if (event.key === null || event.key === key) sync();
    });
    window.addEventListener('pageshow', function (event) { if (event.persisted) sync(); });
    window.addEventListener('focus', function () {
        if (!check || !check.hasAttribute('aria-busy')) sync();
    });
    return notify;
}
