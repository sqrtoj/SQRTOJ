if (!String.prototype.startsWith) {
    String.prototype.startsWith = function (searchString, position) {
        return this.substr(position || 0, searchString.length) === searchString;
    };
}

if (!String.prototype.endsWith) {
    String.prototype.endsWith = function (searchString, position) {
        var subjectString = this.toString();
        if (typeof position !== 'number' || !isFinite(position) || Math.floor(position) !== position || position > subjectString.length) {
            position = subjectString.length;
        }
        position -= searchString.length;
        var lastIndex = subjectString.lastIndexOf(searchString, position);
        return lastIndex !== -1 && lastIndex === position;
    };
}

// http://stackoverflow.com/a/1060034/1090657
$(function () {
    var hidden = 'hidden';

    // Standards:
    if (hidden in document)
        document.addEventListener('visibilitychange', onchange);
    else if ((hidden = 'mozHidden') in document)
        document.addEventListener('mozvisibilitychange', onchange);
    else if ((hidden = 'webkitHidden') in document)
        document.addEventListener('webkitvisibilitychange', onchange);
    else if ((hidden = 'msHidden') in document)
        document.addEventListener('msvisibilitychange', onchange);
    // IE 9 and lower:
    else if ('onfocusin' in document)
        document.onfocusin = document.onfocusout = onchange;
    // All others:
    else
        window.onpageshow = window.onpagehide
            = window.onfocus = window.onblur = onchange;

    function onchange(evt) {
        var v = 'window-visible', h = 'window-hidden', evtMap = {
            focus: v, focusin: v, pageshow: v, blur: h, focusout: h, pagehide: h
        };

        evt = evt || window.event;
        var stateClass;
        if (evt.type in evtMap)
            stateClass = evtMap[evt.type];
        else
            stateClass = this[hidden] ? 'window-hidden' : 'window-visible';

        document.body.classList.toggle(v, stateClass === v);
        document.body.classList.toggle(h, stateClass === h);

        if ('$' in window)
            $(window).trigger('dmoj:' + stateClass);
    }

    // set the initial state (but only if browser supports the Page Visibility API)
    if (document[hidden] !== undefined)
        onchange({type: document[hidden] ? 'blur' : 'focus'});
});

// Run as soon as the summary is parsed, before the rest of the page can move.
function setupResponsiveDisclosure(panel) {
    var layout = window.matchMedia(panel.dataset.openWhen);
    var summary = panel.querySelector('summary');
    function fit() {
        if (!layout.matches && panel.contains(document.activeElement) && document.activeElement !== summary) return;
        panel.open = layout.matches;
    }
    summary.addEventListener('click', function () { layout.removeEventListener('change', fit); }, {once: true});
    layout.addEventListener('change', fit);
    fit();
}

// A search within a list of choices must never submit the surrounding form.
function setupChoiceSearch(search, list, empty) {
    function key(value) {
        return value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').trim();
    }
    function filter() {
        var term = key(search.value);
        var found = false;
        list.querySelectorAll('label').forEach(function (label) {
            var input = label.querySelector('input');
            label.hidden = !key(label.textContent + ' ' + input.value).includes(term);
            if (!label.hidden) found = true;
        });
        empty.hidden = found;
    }
    search.hidden = false;
    search.addEventListener('input', function (event) { if (!event.isComposing) filter(); });
    search.addEventListener('compositionend', filter);
    search.addEventListener('keydown', function (event) {
        if (event.isComposing || event.keyCode === 229) return;
        if (event.key === 'Escape' && search.value) {
            event.preventDefault();
            search.value = '';
            filter();
        } else if (event.key === 'Enter') {
            event.preventDefault();
            var first = list.querySelector('label:not([hidden]) input:enabled');
            if (first) first.focus();
        }
    });
    if (search.value) filter();
}

function register_toggle(link) {
    link.click(function () {
        var toggled = link.next('.toggled');
        if (toggled.is(':visible')) {
            toggled.hide(400);
            link.removeClass('open');
            link.addClass('closed');
        } else {
            toggled.show(400);
            link.addClass('open');
            link.removeClass('closed');
        }
    });
}

$(function register_all_toggles() {
    $('.toggle').each(function () {
        register_toggle($(this));
    });
});

$(function () {
    document.querySelectorAll('#user-menu-toggle img, .profile-avatar img').forEach(function (avatar) {
        function showInitial() {
            avatar.hidden = true;
            avatar.nextElementSibling.hidden = false;
        }
        avatar.addEventListener('error', showInitial);
        if (avatar.complete && !avatar.naturalWidth) showInitial();
    });

    var navigation = document.getElementById('navigation');
    var directory = document.getElementById('nav-directory');
    if (navigation && directory) {
        // Keep one native menu until the responsive navigation can take over.
        var directoryFocused = directory.contains(document.activeElement);
        directory.replaceWith(directory.querySelector('.nav-pages'), document.getElementById('user-links'));
        var toggles = navigation.querySelectorAll('button[aria-controls]');
        var navList = document.getElementById('nav-list');
        var navMore = document.getElementById('nav-more');
        var menuButton = document.getElementById('navicon');
        var items = Array.from(navList.children);
        var pages = navList.parentElement;
        var signup = navigation.querySelector('.anon-signup');
        navMore.hidden = false;

        function setExpanded(button, expanded) {
            button.setAttribute('aria-expanded', String(expanded));
            document.getElementById(button.getAttribute('aria-controls')).classList.toggle('show-list', expanded);
        }

        function closeOutside(target) {
            toggles.forEach(function (button) {
                var panel = document.getElementById(button.getAttribute('aria-controls'));
                if (button.getAttribute('aria-expanded') === 'true' &&
                    !button.contains(target) && !panel.contains(target)) setExpanded(button, false);
            });
        }

        toggles.forEach(function (button) {
            button.addEventListener('click', function () {
                var opening = button.getAttribute('aria-expanded') !== 'true';
                setExpanded(button, opening);
                if (!opening) closeOutside(button);
            });
        });
        document.addEventListener('click', function (event) { closeOutside(event.target); });
        document.addEventListener('focusin', function (event) { closeOutside(event.target); });
        document.addEventListener('keydown', function (event) {
            if (event.key !== 'Escape' || !event.target.closest('#navigation, #user-links')) return;
            var panel = event.target.closest('ul.show-list');
            var last = event.target.closest('button[aria-expanded="true"]') ||
                (panel && navigation.querySelector('[aria-controls="' + panel.id + '"]'));
            if (last) {
                setExpanded(last, false);
                last.focus();
            }
        });

        // Keep the configured order and move only the links that cannot fit.
        function fitNavigation() {
            var focus = document.activeElement;
            var available = pages.clientWidth;
            var focusedSection = focus.closest('#nav-list > li, #nav-more > li');
            pages.querySelectorAll('button[aria-expanded="true"]').forEach(function (button) {
                setExpanded(button, false);
            });
            items.slice(navList.childElementCount).forEach(function (item) { navList.appendChild(item); });
            var widths = items.map(function (item) { return item.getBoundingClientRect().width; });
            var total = widths.reduce(function (sum, width) { return sum + width; }, 0);
            menuButton.hidden = total <= available && !(signup && !signup.offsetWidth);
            if (!menuButton.hidden) {
                available -= menuButton.offsetWidth;
                for (var i = items.length - 1; i >= 0 && total > available; i--) {
                    navMore.prepend(items[i]);
                    total -= widths[i];
                }
            }
            pages.classList.add('nav-ready');
            if (navMore.contains(focus)) menuButton.focus();
            else if (navList.contains(focus)) {
                // A nested link is now hidden. Return to the visible section opener.
                if (focus.offsetWidth) focus.focus();
                else focusedSection?.querySelector('.nav-expand')?.focus();
            }
            else if (menuButton.hidden && focus === menuButton) navList.querySelector('a')?.focus();
        }
        if (window.ResizeObserver) new ResizeObserver(fitNavigation).observe(pages);
        else window.addEventListener('resize', fitNavigation);
        fitNavigation();
        if (directoryFocused) (menuButton.hidden ? navList.querySelector('a') : menuButton)?.focus();
        document.fonts.ready.then(fitNavigation);
        document.getElementById('set_language').addEventListener('submit', function () {
            if (!this.hasAttribute('data-private')) this.elements.next.value = location.pathname + location.search + location.hash;
        });
    }

    document.addEventListener('submit', function (event) {
        var form = event.target;
        var prompt = form.dataset.confirm;
        if (form.dataset.confirmDelete && form.querySelector('input[name$="-DELETE"]:checked')) {
            prompt = form.dataset.confirmDelete;
        }
        if (prompt && (!navigator.onLine || !window.confirm(prompt))) event.preventDefault();
    }, true);

    document.querySelectorAll('.auth-password button').forEach(function (button) {
        var input = document.getElementById(button.getAttribute('aria-controls'));
        if (!input || input.type !== 'password') return;
        function reveal(visible) {
            input.type = visible ? 'text' : 'password';
            button.setAttribute('aria-pressed', String(visible));
        }
        function mask() { reveal(false); }
        button.hidden = false;
        button.addEventListener('click', function () { reveal(input.type === 'password'); });
        input.form.addEventListener('submit', mask);
        input.form.addEventListener('reset', mask);
        window.addEventListener('pagehide', mask);
        document.addEventListener('visibilitychange', function () { if (document.hidden) mask(); });
    });

    var networkStatus = document.getElementById('network-status');
    if (networkStatus) {
        var interrupted = document.createElement('p');
        interrupted.className = 'search-offline field-error';
        interrupted.setAttribute('role', 'status');
        function protectSearch(event, form) {
            if (!form || navigator.onLine || event.defaultPrevented) return;
            event.preventDefault();
            form.append(interrupted);
            interrupted.textContent = networkStatus.dataset.searchOffline;
        }
        document.addEventListener('submit', function (event) {
            if (event.target.matches('form[role=search]:not(#user-search)')) protectSearch(event, event.target);
        });
        document.addEventListener('click', function (event) {
            if (navigator.onLine || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            var link = event.target.closest('form[role=search] a, .submission-toolbar .applied-filters a, [data-search-tab]');
            if (link) protectSearch(event, link.closest('form') || document.querySelector('.submission-filters'));
        });
        function updateNetworkStatus() {
            networkStatus.hidden = navigator.onLine;
            if (navigator.onLine) interrupted.remove();
        }
        window.addEventListener('online', updateNetworkStatus);
        window.addEventListener('offline', updateNetworkStatus);
        window.addEventListener('pageshow', updateNetworkStatus);
        updateNetworkStatus();
    }

    $.ajaxSetup({
        beforeSend: function (xhr, settings) {
            if (!(/^(GET|HEAD|OPTIONS|TRACE)$/.test(settings.type)) && !this.crossDomain)
                xhr.setRequestHeader('X-CSRFToken', $.cookie('csrftoken'));
        }
    });
});

if (!Date.now) {
    Date.now = function () {
        return new Date().getTime();
    };
}

$(document).on('martor:preview', function (event, content) { registerScrollRegions(content[0]); });

function prepareDiscussionContent(content) {
    window.loadLegacyIcons?.(content);
    registerScrollRegions(content);
    if (window.add_code_copy_buttons) window.add_code_copy_buttons($(content));
    window.sqrtojTypeset?.(content);
}

// Keep only a baseline in memory. FormData includes the values mirrored by Ace and Select2.
var draftBaselines = new WeakMap();

function draftSnapshot(form) {
    return JSON.stringify(Array.from(new FormData(form), function (entry) {
        var value = entry[1];
        return [entry[0], value instanceof File ? [value.name, value.size, value.name ? value.lastModified : 0] : value];
    }));
}

function trackDraft(form, snapshot) {
    draftBaselines.set(form, snapshot || draftSnapshot(form));
}

function hasUnsentDraft() {
    if (document.querySelector('[data-guard-leave]:not([hidden])')) return true;
    return Array.from(document.querySelectorAll('form[data-guard-draft]:not([data-posting])')).some(function (form) {
        return draftBaselines.has(form) && draftBaselines.get(form) !== draftSnapshot(form);
    });
}

$(function () {
    var forms = document.querySelectorAll('form[data-guard-draft]');
    if (!forms.length) return;
    forms.forEach(function (form) { trackDraft(form); });
    var error = document.querySelector('form[data-guard-draft] [role=alert]:not([hidden]):not(:empty)');
    if (error) {
        error.tabIndex = -1;
        error.focus();
    }
    window.addEventListener('beforeunload', function (event) {
        if (!hasUnsentDraft()) return;
        event.preventDefault();
        event.returnValue = '';
        // A cancelled navigation must not strand a different form in its sending state.
        document.querySelectorAll('form[data-posting]').forEach(function (form) {
            form.removeAttribute('data-posting');
            $(form).find('[data-sending]').prop('disabled', false).removeAttr('data-sending');
        });
    });
});

function count_down(label) {
    var initial = parseInt(label.attr('data-secs'), 10);
    if (!Number.isFinite(initial) || label.data('counting')) return;
    label.data('counting', true);
    var start = Date.now();

    var timer = setInterval(update, 1000);
    update();

    function update() {
        var time = Math.max(0, Math.round(initial - (Date.now() - start) / 1000));
        if (time <= 0) {
            clearInterval(timer);
            setTimeout(function() {
                if (navigator.onLine && !document.querySelector('.solution-form, [aria-busy=true], [data-posting]') &&
                        !hasUnsentDraft() &&
                        !window.documentPictureInPicture?.window) {
                    // Always navigate with GET, even when a server-rendered form returned this page.
                    window.location.replace(window.location.href.split('#')[0]);
                }
            }, 2000);
        }
        var d = Math.floor(time / 86400);
        var h = Math.floor(time % 86400 / 3600);
        var m = Math.floor(time % 3600 / 60);
        var s = time % 60;
        if (d > 0) {
            var day_str = ngettext('%s day', '%s days', d).replace('%s', d);
            label.text(day_str + ' ' + ('0' + h).slice(-2) + ':' + ('0' + m).slice(-2) + ':' + ('0' + s).slice(-2));
        } else {
            label.text(('0' + h).slice(-2) + ':' + ('0' + m).slice(-2) + ':' + ('0' + s).slice(-2));
        }
    }
}

function register_time(elems, limit) {
    if (!elems.length || !window.Intl || !Intl.RelativeTimeFormat) return;
    var relative = new Intl.RelativeTimeFormat(document.documentElement.lang, {numeric: 'auto'});
    limit = limit || 60;
    elems.each(function () {
        var $this = $(this);
        var time = Date.parse(this.dateTime || $this.attr('data-iso'));
        if (!Number.isFinite(time)) return;
        var absolute = $this.text();
        var rel_format = $this.attr('data-format') || '{time}';

        function update() {
            if (!$this[0].isConnected) return;
            if ($('body').hasClass('window-hidden')) {
                $(window).one('dmoj:window-visible', update);
                return;
            }
            var seconds = Math.round((time - Date.now()) / 1000);
            if (Math.abs(seconds) >= limit) {
                $this.text(absolute);
                return;
            }
            $this.text(rel_format.replace('{time}', relative.format(seconds, 'second')));
            setTimeout(update, 10000);
        }

        update();
    });
}

$(function () {
    register_time($('.time-with-rel'));

    // Listen after form-specific handlers so a cancelled confirmation never locks the form.
    window.addEventListener('submit', function (event) {
        var form = event.target;
        if (event.defaultPrevented || form.matches('.solution-form, [method=dialog]')) return;
        var guarded = form.matches('[data-guard-draft], [data-guard-submit]');
        if (form.hasAttribute('data-posting') || (guarded && !navigator.onLine)) {
            event.preventDefault();
            return;
        }
        if (guarded) form.setAttribute('data-posting', '');
        // Wait for the submitter's name and value to be included in the request.
        setTimeout(function () {
            if (event.defaultPrevented) {
                form.removeAttribute('data-posting');
                return;
            }
            $(form).find('button[type=submit], input[type=submit]').filter(':enabled')
                .attr('data-sending', '').prop('disabled', true);
        }, 0);
    });

    window.addEventListener('pageshow', function (event) {
        if (event.persisted) {
            $('[data-sending]:not(form)').prop('disabled', false).removeAttr('data-sending');
            $('form[data-posting]').removeAttr('data-posting');
        }
    });

    // Bring the active tab into view on horizontally-scrollable tab strips so it
    // isn't left offscreen on narrow viewports. Scroll the strip itself instead
    // of the whole page to avoid unwanted vertical jumps.
    $('.tabs > ul').each(function () {
        var strip = this;
        var active = $(strip).children('li.active')[0];
        if (!active || strip.scrollWidth <= strip.clientWidth)
            return;
        if (active.offsetLeft >= strip.scrollLeft &&
            active.offsetLeft + active.offsetWidth <= strip.scrollLeft + strip.clientWidth)
            return;
        var target = active.offsetLeft - (strip.clientWidth - active.offsetWidth) / 2;
        strip.scrollLeft = Math.max(0, target);
    });

    // Keep the footer copyright year current without a template rebuild.
    $('.js-current-year').text(new Date().getFullYear());
});

$(function () {
    // Close dismissable boxes
    $("a.close, .alert-dismissable > button.close, .alert-dismissible > button.close").click(function () {
        var $closer = $(this);
        $closer.parent().fadeOut(200);
    });
});
