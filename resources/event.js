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
                try {
                    callback(data);
                } catch (error) {
                    console.error('Live update callback failed', error);
                }
            });
        }
    }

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

    function init_websocket() {
        if (is_closed) {
            return;
        }
        clear_reconnect_timer();
        receiver.websocket = new WebSocket(websocket_path);
        receiver.websocket.onopen = function () {
            receiver.websocket.send(JSON.stringify({
                command: 'start-msg',
                start: receiver.last_msg,
            }));
            receiver.websocket.readyForData = true;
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
            if (receiver.auto_reconnect && !is_closed) {
                console.log('Lost websocket connection! Attempt reconnecting in 1 second...');
                reconnect_timeout = setTimeout(function () {
                    reconnect_timeout = null;
                    init_websocket();
                }, 1000);
                set_filters();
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
            filter_timeout = setTimeout(function () {
                filter_timeout = null;
                if (is_closed) {
                    return;
                }
                if (receiver.websocket &&
                    receiver.websocket.readyState === WebSocket.OPEN &&
                    receiver.websocket.readyForData === true) {
                    receiver.websocket.send(JSON.stringify({
                        command: 'set-filter',
                        filter: receiver.channels,
                    }));
                } else if (receiver.websocket || receiver.auto_reconnect) {
                    set_filters();
                }
            }, 200);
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

            clearTimeout(filter_timeout);
            set_filters();
        }
        this.events[event_name].registerCallback(callback);
    };

    this.onwsclose = function (callback) {
        if (!this.events[onwsclose_secret]) {
            this.events[onwsclose_secret] = new Event();
        }
        this.events[onwsclose_secret].registerCallback(callback);
    };
}
