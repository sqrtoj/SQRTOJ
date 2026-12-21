(function ($) {
    'use strict';

    function setupFormset(form, group) {
        var prefix = group.dataset.formset;
        var total = form.elements[prefix + '-TOTAL_FORMS'];
        var maximum = form.elements[prefix + '-MAX_NUM_FORMS'];
        var template = group.querySelector('template');
        var add = group.querySelector('[data-add-record]');
        var undo = group.querySelector('[data-undo-record]');
        var records = group.getElementsByClassName('editor-record');
        var nextId = Number(total.value);
        var removed;

        function updateRows(start) {
            total.value = records.length;
            add.disabled = undo.disabled = records.length >= Number(maximum.value);
            // Django needs contiguous names. Labels, help text and Select2 keep stable IDs.
            for (let index = start; index < records.length; ++index) {
                var row = records[index];
                row.setAttribute('aria-label', group.dataset.rowLabel.replace('%(number)s', index + 1));
                row.querySelectorAll('[name]').forEach(function (field) {
                    field.name = field.name.replace(/-\d+-/, '-' + index + '-');
                });
            }
        }

        function focusRow(record) {
            (record.querySelector('.select2-selection') || record.querySelector('select')).focus();
        }

        function removeRow(record) {
            if (removed) {
                var previous = removed.row.querySelector('select.select2-hidden-accessible');
                if (previous) $(previous).select2('destroy');
            }
            removed = {row: record, index: Array.prototype.indexOf.call(records, record)};
            record.replaceWith(undo);
            undo.hidden = false;
            updateRows(removed.index);
            undo.focus();
        }

        undo.addEventListener('click', function () {
            if (!removed || undo.disabled) return;
            undo.replaceWith(removed.row);
            updateRows(removed.index);
            focusRow(removed.row);
            removed = null;
        });

        add.hidden = false;
        // A pending caret scroll from a distant field can run after a row button gets focus.
        group.addEventListener('focusin', function (event) {
            var button = event.target;
            if (!button.matches('button')) return;
            requestAnimationFrame(function () {
                if (document.activeElement === button) button.scrollIntoView({block: 'nearest'});
            });
        });
        updateRows(records.length);
        add.addEventListener('click', function () {
            if (add.disabled) return;
            add.insertAdjacentHTML('beforebegin', template.innerHTML.replace(/__prefix__/g, nextId++));
            var record = add.previousElementSibling;
            updateRows(records.length - 1);
            record.querySelector('[data-remove-record]').addEventListener('click', function () {
                removeRow(record);
            });
            var select = record.querySelector('select');
            if (select.matches('.django-select2') && $.fn.djangoSelect2) {
                $(select).djangoSelect2({dropdownAutoWidth: true});
                labelSelectFields(record);
            }
            focusRow(record);
        });
        var details = group.closest('details');
        if (details) group.addEventListener('invalid', function () { details.open = true; }, true);
    }

    function usernames(text) {
        var names = new Map();
        text.split(/[\s,]+/).forEach(function (name) {
            if (name) names.set(name.toLowerCase(), name);
        });
        return names;
    }

    // Keep escaped GET requests small even when a whole class is pasted.
    function lookupQueries(names) {
        var groups = [];
        var query = '';
        names.forEach(function (name) {
            var term = new URLSearchParams([['multiple_terms[]', name]]).toString();
            if (term.length > 3500) return; // Too long to be a username. Leave it for correction.
            if (query && query.length + term.length >= 3500) {
                groups.push(query);
                query = '';
            }
            query += (query ? '&' : '') + term;
        });
        if (query) groups.push(query);
        return groups;
    }

    // Keep the server's display labels, including organization members' full names.
    function selectMatches(field, names, users) {
        if (!Array.isArray(users) || !users.every(function (user) {
            return Number.isSafeInteger(user?.id) && typeof user.text === 'string' &&
                typeof user.username === 'string' && names.has(user.username.toLowerCase());
        })) return null;

        var options = new Map(Array.from(field.options, function (option) { return [option.value, option]; }));
        var matches = new Map(users.map(function (user) { return [user.username.toLowerCase(), user]; }));
        var missing = [];
        names.forEach(function (name, key) {
            var user = matches.get(key);
            if (!user) {
                missing.push(name);
                return;
            }
            var option = options.get(String(user.id));
            if (option) option.selected = true;
            else field.add(new Option(user.text, user.id, false, true));
        });
        if (matches.size) $(field).trigger('change');
        return missing;
    }

    function setupUserList(field, form) {
        var instance = $(field).data('select2');
        if (!instance) return;
        var search = instance.$selection.find('input')[0];
        var batch = field.closest('.form-field').querySelector('.user-batch');
        var input = batch.querySelector('textarea');
        var add = batch.querySelector('[data-add]');
        var serverError = batch.querySelector('[role=alert]');
        var feedback = batch.nextElementSibling;
        var labels = feedback.dataset;
        var request;

        function report(message, failed) {
            feedback.textContent = message;
            feedback.classList.toggle('field-error', Boolean(failed));
        }

        function resetFeedback() {
            input.removeAttribute('aria-invalid');
            if (serverError) {
                serverError.hidden = true;
                input.setAttribute('aria-describedby', input.getAttribute('aria-describedby').replace(' ' + serverError.id, ''));
            }
            report('');
        }

        function closeBatch() {
            if (request) request.abort();
            var restoreFocus = batch.contains(document.activeElement);
            input.value = '';
            batch.open = false;
            resetFeedback();
            if (restoreFocus) search.focus();
        }

        function editBatch(text) {
            if (request) request.abort();
            search.value = '';
            instance.close();
            batch.open = true;
            input.value = [input.value, text].filter(Boolean).join(', ');
            resetFeedback();
            input.focus();
        }

        function finishLookup(names, users) {
            var missing = selectMatches(field, names, users);
            if (!missing) return report(labels.failed, true);
            var count = labels.matched + ' ' + (names.size - missing.length) + '/' + names.size;
            if (!missing.length) {
                closeBatch();
                report(count);
                return;
            }
            input.value = missing.join(', ');
            input.setAttribute('aria-invalid', 'true');
            if (document.activeElement === add) input.focus();
            report(count + '. ' + labels.missing, true);
        }

        function checkNames() {
            if (request) return;
            var names = usernames(input.value);
            if (!names.size) return closeBatch();
            resetFeedback();
            if (!navigator.onLine) return report(labels.offline, true);
            var queries = lookupQueries(names);
            var users = [];
            if (!queries.length) return finishLookup(names, users);
            report(labels.loading);
            add.setAttribute('aria-busy', 'true');
            add.setAttribute('aria-disabled', 'true');

            function next() {
                request = $.ajax({
                    url: instance.dataAdapter.ajaxOptions.url, data: queries.shift(),
                    dataType: 'json', timeout: 12000
                });
                request.always(function () {
                    request = null;
                }).done(function (response) {
                    if (!Array.isArray(response?.results)) return report(labels.failed, true);
                    users.push(...response.results);
                    if (queries.length) return next();
                    finishLookup(names, users);
                }).fail(function (_, status) {
                    if (status !== 'abort') report(navigator.onLine ? labels.failed : labels.offline, true);
                }).always(function () {
                    if (request) return;
                    add.removeAttribute('aria-busy');
                    add.removeAttribute('aria-disabled');
                });
            }
            next();
        }

        // An input[type=search] would otherwise strip newlines from a pasted column.
        search.addEventListener('paste', function (event) {
            var text = event.clipboardData?.getData('text/plain');
            if (!text || !/\S[\s,]+\S/.test(text)) return;
            event.preventDefault();
            editBatch(search.value.slice(0, search.selectionStart) + text + search.value.slice(search.selectionEnd));
        });
        search.addEventListener('keydown', function (event) {
            if (event.key !== 'Enter' || event.isComposing || !/\S[\s,]+\S/.test(search.value)) return;
            event.preventDefault();
            event.stopPropagation();
            editBatch(search.value);
            checkNames();
        }, true);
        input.addEventListener('input', function () {
            if (request) request.abort();
            resetFeedback();
        });
        input.addEventListener('keydown', function (event) {
            if (event.key === 'Enter' && !event.isComposing && !event.shiftKey) {
                event.preventDefault();
                checkNames();
            }
        });
        add.addEventListener('click', checkNames);
        batch.querySelector('[data-discard]').addEventListener('click', closeBatch);
        batch.addEventListener('keydown', function (event) {
            if (!batch.open || event.key !== 'Escape' || event.isComposing) return;
            event.preventDefault();
            if (request) {
                request.abort();
                report('');
            }
            batch.open = false;
            batch.querySelector('summary').focus();
        });
        batch.addEventListener('toggle', function () {
            if (!batch.open && request) {
                request.abort();
                report('');
            }
        });
        form.addEventListener('submit', function (event) {
            if (!usernames(input.value).size) return;
            event.preventDefault();
            batch.open = true;
            if (!request) report(labels.missing, true);
            input.focus();
        });
        $(field).on('change', function () { if (!input.value) report(''); });
        add.parentElement.hidden = false;
    }

    function setupIndex(index, form) {
        var links = Array.from(index.querySelectorAll('nav a'));
        var targets = links.map(function (link) { return document.getElementById(link.hash.slice(1)); });
        var summary = index.querySelector('summary');
        var layout = window.matchMedia(index.dataset.openWhen);
        var current;
        var frame;

        function mark(link) {
            if (!link || link === current) return;
            if (current) current.removeAttribute('aria-current');
            link.setAttribute('aria-current', 'location');
            current = link;
        }

        function visit(link, navigating) {
            if (!link) return;
            var target = targets[links.indexOf(link)];
            if (target.matches('summary')) target.parentElement.open = true;
            mark(link);
            // Back and Forward can restore the old scroll position without moving keyboard focus.
            if (navigating || document.activeElement === document.body) target.focus({preventScroll: true});
            // Editor startup and opening the language limits can move the heading.
            requestAnimationFrame(function () {
                if (target === document.activeElement && link.hash === location.hash) target.scrollIntoView();
            });
        }

        function followHash(event) {
            visit(links.find(function (link) { return link.hash === location.hash; }), Boolean(event));
        }

        function focusedSection(edge) {
            var active = document.activeElement;
            if (!form.contains(active)) return;
            var atEnd = window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 1;
            if (!atEnd && targets.includes(active)) return;
            // A focused field can be several headings below the reading edge on a tall screen.
            var bounds = active.getBoundingClientRect();
            if (bounds.bottom <= edge || bounds.top >= window.innerHeight) return;
            for (var i = targets.length - 1; i >= 0; --i) {
                var before = targets[i].compareDocumentPosition(active) & Node.DOCUMENT_POSITION_FOLLOWING;
                if (targets[i] === active || before) {
                    return links[i];
                }
            }
        }

        // Track the heading at the reading edge without creating history entries while scrolling.
        function followScroll() {
            frame = null;
            if (!layout.matches) return;
            var edge = index.getBoundingClientRect().top + 1;
            var focused = focusedSection(edge);
            if (focused) return mark(focused);
            for (var i = targets.length - 1; i >= 0; i--) {
                if (targets[i].getBoundingClientRect().top <= edge) return mark(links[i]);
            }
            mark(links[0]);
        }

        function scheduleUpdate() {
            if (layout.matches && !frame) frame = requestAnimationFrame(followScroll);
        }

        if (!form.hasAttribute('data-unsaved')) followHash();
        scheduleUpdate();
        form.addEventListener('focusin', scheduleUpdate);
        window.addEventListener('hashchange', followHash);
        window.addEventListener('scroll', scheduleUpdate, {passive: true});
        window.addEventListener('resize', scheduleUpdate);
        index.addEventListener('keydown', function (event) {
            if (layout.matches || !index.open || event.key !== 'Escape') return;
            index.open = false;
            summary.focus();
        });
        index.addEventListener('click', function (event) {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            var link = event.target.closest('a[href^="#"]');
            if (!link) return;
            if (!layout.matches) index.open = false;
            if (link.hash === location.hash) visit(link);
        });
    }

    $(function () {
        var form = document.querySelector('.editor-form');
        if (!form) return;
        var index = document.querySelector('.editor-index');
        if (index) setupIndex(index, form);
        labelSelectFields(form);
        form.querySelectorAll('[data-formset]').forEach(function (group) { setupFormset(form, group); });
        form.querySelectorAll('#id_testers, #id_private_contestants').forEach(function (field) {
            setupUserList(field, form);
        });
    });
}(jQuery));
