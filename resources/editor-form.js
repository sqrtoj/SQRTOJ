(function ($) {
    'use strict';

    function setupFormset(form, group) {
        var prefix = group.dataset.formset;
        var total = form.elements[prefix + '-TOTAL_FORMS'];
        var maximum = form.elements[prefix + '-MAX_NUM_FORMS'];
        var template = group.querySelector('template');
        var add = group.querySelector('[data-add-record]');
        add.hidden = false;
        add.disabled = Number(total.value) >= Number(maximum.value);
        add.addEventListener('click', function () {
            if (add.disabled) return;
            add.insertAdjacentHTML('beforebegin', template.innerHTML.replace(/__prefix__/g, total.value));
            var record = add.previousElementSibling;
            total.value = Number(total.value) + 1;
            add.disabled = Number(total.value) >= Number(maximum.value);
            var select = record.querySelector('select');
            if (select.matches('.django-select2') && $.fn.djangoSelect2) {
                $(select).djangoSelect2({dropdownAutoWidth: true});
                labelSelectFields(record);
                record.querySelector('.select2-selection').focus();
            } else {
                select.focus();
            }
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

    $(function () {
        var form = document.querySelector('.editor-form');
        if (!form) return;
        labelSelectFields(form);
        form.querySelectorAll('[data-formset]').forEach(function (group) { setupFormset(form, group); });
        form.querySelectorAll('#id_testers, #id_private_contestants').forEach(function (field) {
            setupUserList(field, form);
        });
    });
}(jQuery));
