function WSEventDispatcher(websocket_path, polling_base, last_msg) {
    this.websocket_path = websocket_path;
    this.polling_path = polling_base;
    this.connected = false;
    this.last_msg = last_msg;
    this.events = {};
    this.channels = [];
    this.auto_reconnect = false;

    var receiver = this;
    var onwsclose_secret = 'wsclose_ZQ4hNB3vUc33q7Y7K1os';

    function Event() {
        this.callbacks = [];

        this.registerCallback = function (callback) {
            this.callbacks.push(callback);
        };

        this.fire = function (data) {
            this.callbacks.forEach((callback) => {
                callback(data);
            });
        }
    }

    var connection = new Event();
    var retry_delay = 1000;
    var poll_retry_timeout = null;
    var reconnect_timeout = null;
    var filter_timeout = null;
    var is_closed = false;

    function clear_poll_timer() {
        if (poll_retry_timeout !== null) {
            clearTimeout(poll_retry_timeout);
            poll_retry_timeout = null;
        }
    }

    function clear_reconnect_timer() {
        if (reconnect_timeout !== null) {
            clearTimeout(reconnect_timeout);
            reconnect_timeout = null;
        }
    }

    function clear_filter_timer() {
        if (filter_timeout !== null) {
            clearTimeout(filter_timeout);
            filter_timeout = null;
        }
    }

    function handle_message(data) {
        if (!data || data.error || data.type === 'error') {
            return;
        }
        if (data.channel) {
            receiver.dispatch(data.channel, data.message);
        }
        if (data.id !== undefined && data.id !== null) {
            receiver.last_msg = data.id;
        }
    }

    function init_poll() {
        if (is_closed || !receiver.channels.length) {
            return;
        }
        clear_poll_timer();
        if (receiver.polling_request) {
            receiver.polling_request.abort();
            receiver.polling_request = null;
        }
        function long_poll() {
            if (is_closed || !receiver.channels.length) {
                return;
            }
            clear_poll_timer();
            receiver.polling_request = $.ajax({
                url: receiver.polling_path,
                data: {last: receiver.last_msg},
                success: function (data, status, jqXHR) {
                    receiver.polling_request = null;
                    handle_message(data);
                    if (!is_closed && receiver.channels.length) {
                        long_poll();
                    }
                },
                error: function (jqXHR, status, error) {
                    receiver.polling_request = null;
                    if (is_closed || !receiver.channels.length) {
                        return;
                    }
                    if (jqXHR.status == 504) {
                        long_poll();
                    } else if (jqXHR.statusText !== 'abort') {
                        console.log('Long poll failure: ' + status);
                        console.log(jqXHR);
                        clear_poll_timer();
                        poll_retry_timeout = setTimeout(function () {
                            poll_retry_timeout = null;
                            long_poll();
                        }, 2000);
                    }
                },
                dataType: 'json',
            });
        }
        long_poll();
    }

    function send_websocket_filters() {
        if (receiver.websocket && receiver.websocket.readyState === WebSocket.OPEN && receiver.channels.length) {
            receiver.websocket.send(JSON.stringify({
                command: 'set-filter',
                filter: receiver.channels,
            }));
        }
    }

    function init_websocket() {
        if (is_closed) {
            return;
        }
        clear_reconnect_timer();
        window.removeEventListener('online', init_websocket);
        if (!navigator.onLine) {
            window.addEventListener('online', init_websocket, {once: true});
            return;
        }
        receiver.websocket = new WebSocket(websocket_path);
        receiver.websocket.onopen = function () {
            receiver.websocket.send(JSON.stringify({
                command: 'start-msg',
                start: receiver.last_msg,
            }));
            clear_filter_timer();
            send_websocket_filters();
            retry_delay = 1000;
            connection.fire(true);
        };
        receiver.websocket.onmessage = function (event) {
            try {
                var data = JSON.parse(event.data);
                handle_message(data);
            } catch (e) {}
        };
        receiver.websocket.onclose = function (event) {
            receiver.websocket = null;
            clear_filter_timer();
            clear_reconnect_timer();
            if (!is_closed) connection.fire(false);
            if (receiver.auto_reconnect && !is_closed) {
                reconnect_timeout = setTimeout(function () {
                    reconnect_timeout = null;
                    init_websocket();
                }, retry_delay);
                retry_delay = Math.min(retry_delay * 2, 30000);
            } else if (!is_closed && event.code !== 1000) {
                receiver.dispatch(onwsclose_secret, event);
            }
        };
    }

    function init_connection() {
        if (window.WebSocket) {
            init_websocket();
        }
    }

    function set_filters() {
        clear_filter_timer();
        if (is_closed) {
            return;
        }
        if (window.WebSocket) {
            if (receiver.websocket && receiver.websocket.readyState === WebSocket.OPEN) {
                filter_timeout = setTimeout(function () {
                    filter_timeout = null;
                    send_websocket_filters();
                }, 0);
            }
        } else {
            clear_poll_timer();
            if (receiver.polling_request) {
                receiver.polling_request.abort();
                receiver.polling_request = null;
            }
            if (!receiver.channels.length) {
                return;
            }
            receiver.polling_path = polling_base + receiver.channels.join('|');
            init_poll();
        }
    }

    this.close = function () {
        is_closed = true;
        window.removeEventListener('online', init_websocket);
        this.auto_reconnect = false;
        clear_filter_timer();
        clear_reconnect_timer();
        clear_poll_timer();
        if (this.polling_request) {
            this.polling_request.abort();
            this.polling_request = null;
        }
        if (this.websocket) {
            this.websocket.close(1000);
            this.websocket = null;
        }
    };

    this.dispatch = function (event_name, data) {
        var event = this.events[event_name];
        if (event) {
            event.fire(data);
        }
    };

    this.on = function (event_name, callback) {
        if (!this.connected) {
            this.connected = true;
            init_connection();
        }
        if (!this.events[event_name]) {
            this.events[event_name] = new Event();
            this.channels.push(event_name);

            set_filters();
        }
        this.events[event_name].registerCallback(callback);
    };

    this.onconnectionchange = function (callback) {
        connection.registerCallback(callback);
    };

    this.onwsclose = function (callback) {
        if (!this.events[onwsclose_secret]) {
            this.events[onwsclose_secret] = new Event();
        }
        this.events[onwsclose_secret].registerCallback(callback);
    };
}
