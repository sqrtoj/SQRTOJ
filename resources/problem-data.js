(function () {
    'use strict';

    const form = document.getElementById('problem-data');
    const setting = name => form.elements['problem-data-' + name];
    const messages = document.getElementById('case-messages').content;
    const message = name => messages.querySelector('[data-message="' + name + '"]').textContent;
    const table = document.getElementById('case-table');
    const body = table.tBodies[0];
    const template = document.getElementById('case-template');
    const total = form.elements['cases-TOTAL_FORMS'];
    const limit = Number(form.dataset.limit);
    const budget = Number(form.dataset.rowBudget);
    const maxForms = Number(form.dataset.maxForms);
    const fieldLimit = Number(form.dataset.fieldLimit || Infinity);
    const generator = form.hasAttribute('data-generator');
    const add = document.getElementById('add-case-row');
    const first = document.getElementById('add-case-first-row');
    const removeAll = document.getElementById('delete-all');
    const feedback = document.getElementById('case-feedback');
    const error = document.getElementById('case-error');
    const field = (row, name) => row.querySelector('[name$="-' + name + '"]');
    const archive = setting('zipfile');
    const fileList = document.getElementById('case-files');
    const savedFiles = Array.from(fileList.options, option => option.value);
    const warning = document.getElementById('archive-error');
    const savedWarning = warning.hidden ? '' : warning.textContent;
    let files = new Set(savedFiles);
    let reading = false;
    let invalidField;

    function clearCaseError() {
        if (!invalidField) return;
        invalidField.removeAttribute('aria-invalid');
        invalidField.removeAttribute('aria-describedby');
        invalidField = null;
        error.textContent = '';
    }

    function caseError(input, name) {
        invalidField = input;
        input.setAttribute('aria-invalid', 'true');
        input.setAttribute('aria-describedby', error.id);
        error.textContent = message(name);
        input.focus();
        return false;
    }

    function validateScores() {
        let emptyBatch;
        let inBatch = false;
        let firstScore;
        let score = 0;
        for (const row of body.rows) {
            if (field(row, 'DELETE').checked) continue;
            const type = field(row, 'type');
            if (type.value !== 'C' && emptyBatch) return caseError(emptyBatch, 'empty-batch');
            if (type.value === 'E' && !inBatch) return caseError(type, 'no-batch');
            emptyBatch = type.value === 'S' ? type : null;
            if (type.value !== 'C') inBatch = type.value === 'S';
            const points = field(row, 'points');
            if (!points.disabled) {
                if (!firstScore) firstScore = points;
                score += points.valueAsNumber;
            }
        }
        if (emptyBatch) return caseError(emptyBatch, 'empty-batch');
        return !firstScore || score > 0 || caseError(firstScore, 'score');
    }

    function show(name, visible) {
        const group = setting(name).closest('.form-field');
        group.hidden = !visible && !group.querySelector('[role=alert]');
        if (setting(name).type === 'number' || setting(name).type === 'file') {
            group.querySelectorAll('input').forEach(input => { input.disabled = group.hidden; });
        }
    }

    function updateSettings() {
        const grader = setting('grader').value;
        const checker = setting('checker').value;
        const fileIO = grader === 'standard' && setting('io_method').value === 'file';
        show('io_method', grader === 'standard');
        show('io_input_file', fileIO);
        show('io_output_file', fileIO);
        show('custom_grader', grader === 'interactive' || grader === 'signature');
        show('custom_header', grader === 'signature');
        show('grader_args', grader === 'signature');
        show('precision', checker.startsWith('floats'));
        show('custom_checker', checker === 'bridged');
        show('checker_type', checker === 'bridged');
        show('percentage', checker === 'bridged' && setting('checker_type').value === 'testlib');
        document.getElementById('checker-guide').hidden = checker !== 'bridged';
    }

    function checkFile(input, active) {
        input.required = active && !generator;
        const missing = input.required && files.size && input.value && !files.has(input.value);
        input.setCustomValidity(missing ? message('missing') : '');
        let note = document.getElementById(input.id + '-missing');
        if (missing && !note) {
            note = document.createElement('div');
            note.id = input.id + '-missing';
            note.className = 'field-error';
            note.textContent = message('missing');
            input.after(note);
        }
        if (note) note.hidden = !missing;
        if (missing) {
            input.setAttribute('aria-invalid', 'true');
            input.setAttribute('aria-describedby', note.id);
        } else if (note && input.getAttribute('aria-describedby') === note.id) {
            input.removeAttribute('aria-invalid');
            input.removeAttribute('aria-describedby');
        }
    }

    function refreshRows() {
        clearCaseError();
        let batch = false;
        const count = body.rows.length;
        const deleted = body.querySelectorAll('[name$="-DELETE"]:checked').length;
        const active = count - deleted;
        const full = active >= limit || active >= budget || count >= maxForms;
        for (const [index, row] of Array.from(body.rows).entries()) {
            const type = field(row, 'type').value;
            const removed = field(row, 'DELETE').checked;
            const order = field(row, 'order');
            order.type = 'hidden';
            order.value = index + 1;
            const number = row.querySelector('.case-number');
            number.hidden = false;
            number.textContent = index + 1;
            row.querySelectorAll('button[aria-label]').forEach(button => {
                if (!button.dataset.label) button.dataset.label = button.getAttribute('aria-label');
                button.setAttribute('aria-label', button.dataset.label + ' · ' + number.textContent);
            });
            row.querySelector('.case-options').hidden = false;
            row.querySelector('[data-move="-1"]').disabled = !index;
            row.querySelector('[data-move="1"]').disabled = index + 1 === count;
            row.querySelector('.add-case-row-below').disabled = full;
            row.classList.toggle('case-deleted', removed);
            row.classList.toggle('case-boundary', type !== 'C');
            row.querySelectorAll('.case-file input').forEach(input => {
                input.hidden = type !== 'C';
                checkFile(input, !removed && type === 'C');
            });
            const inherited = type === 'E' || (type === 'C' && batch);
            field(row, 'points').hidden = inherited;
            field(row, 'points').disabled = inherited || removed;
            field(row, 'points').required = !inherited && !removed;
            row.querySelector('.case-pretest label').hidden = inherited;
            if (!removed && type !== 'C') batch = type === 'S';
        }
        removeAll.checked = count > 0 && deleted === count;
        removeAll.indeterminate = deleted > 0 && deleted < count;
        archive.required = Boolean(active && !generator && (!savedFiles.length || clear?.checked));
        table.parentElement.hidden = !count;
        document.getElementById('no-cases').hidden = Boolean(count);
        document.getElementById('case-count').textContent = active;
        add.disabled = first.disabled = full;
        error.textContent = active >= limit ? message('hard') : active >= budget ? message('budget') :
            count >= maxForms ? message('save') :
            active > Number(form.dataset.softLimit) ? message('soft') : '';
    }

    function makeRow() {
        const fragment = template.content.cloneNode(true);
        const index = Number(total.value);
        fragment.querySelectorAll('[name], [id], [for]').forEach(element => {
            for (const attr of ['name', 'id', 'for']) {
                if (element.hasAttribute(attr)) element.setAttribute(attr, element.getAttribute(attr).replace('__prefix__', index));
            }
        });
        total.value = index + 1;
        return fragment.querySelector('tr');
    }

    function insertRow(before) {
        if (add.disabled) return;
        const row = makeRow();
        body.insertBefore(row, before);
        refreshRows();
        const target = field(row, generator ? 'points' : 'input_file');
        (target.disabled || target.hidden ? field(row, 'type') : target).focus();
    }

    function moveRow(row, before, button) {
        body.insertBefore(row, before);
        refreshRows();
        if (button && !button.disabled) button.focus();
        else field(row, 'type').focus();
    }

    add.hidden = removeAll.hidden = first.closest('th').hidden = false;
    add.addEventListener('click', () => insertRow(null));
    first.addEventListener('click', () => insertRow(body.firstElementChild));
    body.addEventListener('click', event => {
        const button = event.target.closest('button');
        if (!button) return;
        const row = button.closest('tr');
        if (button.classList.contains('add-case-row-below')) insertRow(row.nextElementSibling);
        else if (button.dataset.move === '-1') moveRow(row, row.previousElementSibling, button);
        else if (button.dataset.move === '1') moveRow(row, row.nextElementSibling.nextElementSibling, button);
    });

    let dragging;
    body.addEventListener('dragstart', event => {
        if (!event.target.matches('.case-number')) return;
        dragging = event.target.closest('tr');
        event.dataTransfer.setData('text/plain', event.target.textContent);
        event.dataTransfer.effectAllowed = 'move';
    });
    body.addEventListener('dragover', event => {
        if (!dragging) return;
        event.preventDefault();
        const target = event.target.closest('tr');
        body.querySelector('.case-destination')?.classList.remove('case-destination');
        if (target && target !== dragging) target.classList.add('case-destination');
    });
    body.addEventListener('drop', event => {
        if (!dragging) return;
        event.preventDefault();
        const target = event.target.closest('tr');
        if (target && target !== dragging) {
            moveRow(dragging, dragging.rowIndex < target.rowIndex ? target.nextElementSibling : target);
        }
    });
    body.addEventListener('dragend', () => {
        dragging = null;
        body.querySelector('.case-destination')?.classList.remove('case-destination');
    });

    function markRows(checked) {
        body.querySelectorAll('[name$="-DELETE"]').forEach(input => { input.checked = checked; });
        refreshRows();
    }
    removeAll.addEventListener('change', () => markRows(removeAll.checked));
    const clear = setting('zipfile-clear');
    let previousDeletes;
    function toggleArchive() {
        if (clear.checked) {
            archive.value = '';
            archive.dispatchEvent(new Event('change'));
            if (!generator) {
                previousDeletes = new Set(body.querySelectorAll('[name$="-DELETE"]:checked'));
                markRows(true);
            }
        } else {
            if (previousDeletes) {
                body.querySelectorAll('[name$="-DELETE"]').forEach(input => {
                    input.checked = previousDeletes.has(input);
                });
                previousDeletes = null;
            }
            updateFiles(savedFiles);
        }
    }
    if (clear) clear.addEventListener('change', toggleArchive);

    function fileKey(path) {
        const slash = path.lastIndexOf('/') + 1;
        const directory = path.slice(0, slash);
        const name = path.slice(slash).toLowerCase();
        const pairs = [
            [/^(.+)\.inp?$/, /^(.+)\.(?:out|ok|ans)$/],
            [/^inp?$/, /^(?:out|ok|ans)$/],
            [/^input[._-]?(.+)$/, /^output[._-]?(.+)$/],
            [/^(\d+)$/, /^(\d+)\.a$/]
        ];
        for (const [format, patterns] of pairs.entries()) {
            for (const [side, pattern] of patterns.entries()) {
                const match = name.match(pattern);
                if (match) return {key: directory + format + ':' + (match[1] || ''), side};
            }
        }
    }

    function matchedPairs() {
        const pairs = new Map();
        for (const path of files) {
            const id = fileKey(path);
            if (!id) continue;
            const pair = pairs.get(id.key) || [];
            if (pair[id.side]) return [];
            pair[id.side] = path;
            pairs.set(id.key, pair);
        }
        const result = Array.from(pairs.values());
        if (result.some(pair => !pair[0] || !pair[1])) return [];
        const collator = new Intl.Collator(undefined, {numeric: true});
        return result.sort((a, b) => collator.compare(a[0], b[0]));
    }

    function fillCases() {
        const pairs = matchedPairs();
        if (!pairs.length || pairs.length > limit || pairs.length > budget) {
            feedback.textContent = message(!pairs.length ? 'unmatched' : pairs.length > limit ? 'hard' : 'budget');
            return;
        }
        const rows = document.createDocumentFragment();
        for (const [input, output] of pairs) {
            const row = makeRow();
            field(row, 'input_file').value = input;
            field(row, 'output_file').value = output;
            field(row, 'points').value = 1;
            rows.append(row);
        }
        body.append(rows);
        feedback.textContent = message('filled');
        refreshRows();
    }

    body.addEventListener('change', event => {
        const input = event.target;
        if (!input.closest('.case-file')) return refreshRows();
        const row = input.closest('tr');
        const other = field(row, input.name.endsWith('input_file') ? 'output_file' : 'input_file');
        if (!generator && !other.value && files.has(input.value)) {
            const key = fileKey(input.value);
            if (key) {
                const matches = Array.from(files).filter(path => {
                    const candidate = fileKey(path);
                    return candidate && candidate.key === key.key && candidate.side !== key.side;
                });
                if (matches.length === 1) other.value = matches[0];
            }
        }
        checkFile(other, !field(row, 'DELETE').checked);
    });
    body.addEventListener('input', event => {
        clearCaseError();
        if (event.target.closest('.case-file')) checkFile(event.target, !field(event.target.closest('tr'), 'DELETE').checked);
    });

    function updateFiles(names) {
        files = new Set(names);
        const options = document.createDocumentFragment();
        for (const path of files) options.append(new Option(path, path));
        fileList.replaceChildren(options);
        refreshRows();
    }

    archive.addEventListener('change', async () => {
        const file = archive.files[0];
        const status = document.getElementById('archive-status');
        const save = document.getElementById('submit-button');
        if (file && clear?.checked) {
            clear.checked = false;
            toggleArchive();
        }
        warning.hidden = Boolean(file || clear?.checked || !savedWarning);
        warning.textContent = savedWarning;
        feedback.textContent = '';
        reading = save.disabled = Boolean(file);
        status.hidden = !reading;
        if (!file) return updateFiles(clear?.checked ? [] : savedFiles);
        try {
            const zip = await previewArchive(file);
            if (file !== archive.files[0]) return;
            if (!zip) {
                warning.textContent = message('manual');
                warning.hidden = false;
                return updateFiles([]);
            }
            const names = Object.keys(zip.files).filter(path => !zip.files[path].dir);
            if (!names.length) {
                warning.textContent = message('empty');
                warning.hidden = false;
                archive.value = '';
                return updateFiles(savedFiles);
            }
            updateFiles(names);
            if (!body.rows.length && !generator) fillCases();
            else if (body.rows.length) feedback.textContent = message('kept');
        } catch (exception) {
            if (file !== archive.files[0]) return;
            warning.textContent = message('invalid');
            warning.hidden = false;
            archive.value = '';
            updateFiles(savedFiles);
        } finally {
            if (!archive.files.length || file === archive.files[0]) {
                reading = save.disabled = false;
                status.hidden = true;
            }
        }
    });

    // Keep deletions reversible in the editor. If the full form is too large, Django
    // only needs the row identity and DELETE flag to remove an existing instance.
    function fieldCount(data) {
        let count = 0;
        for (const value of data.values()) {
            if (!(value instanceof File && value.name)) count++;
        }
        return count;
    }
    function omitDiscardedNewCases(data) {
        // Django binds initial rows by index and primary key. Only new rows can be
        // renumbered, and only in the outgoing copy so undo still works locally.
        const initial = Number(data.get('cases-INITIAL_FORMS'));
        const indexes = new Map();
        for (let index = initial; index < Number(total.value); index++) {
            if (!data.has('cases-' + index + '-DELETE')) indexes.set(index, initial + indexes.size);
        }
        if (initial + indexes.size === Number(total.value)) return;
        const fields = [];
        for (const [key, value] of data) {
            const match = /^cases-(\d+)-(.+)$/.exec(key);
            if (match && Number(match[1]) >= initial) fields.push([key, Number(match[1]), match[2], value]);
        }
        for (const [key] of fields) data.delete(key);
        for (const [, index, name, value] of fields) {
            if (indexes.has(index)) data.append('cases-' + indexes.get(index) + '-' + name, value);
        }
        data.set(total.name, initial + indexes.size);
    }
    form.addEventListener('formdata', event => {
        const data = event.formData;
        if (body.rows.length <= budget || fieldCount(data) <= fieldLimit) return;
        for (const input of body.querySelectorAll('input[type=hidden]')) {
            if (!input.value) data.delete(input.name);
        }
        if (fieldCount(data) <= fieldLimit) return;
        for (const input of body.querySelectorAll('.case-deleted [name]')) {
            if (!/-(id|DELETE|order)$/.test(input.name)) data.delete(input.name);
        }
        if (fieldCount(data) > fieldLimit) omitDiscardedNewCases(data);
    });
    form.addEventListener('submit', event => {
        const oversized = body.rows.length > budget && fieldCount(new FormData(form)) > fieldLimit;
        if (reading || oversized || body.rows.length - body.querySelectorAll('[name$="-DELETE"]:checked').length > limit) {
            event.preventDefault();
            if (reading) {
                archive.focus();
                return;
            }
            error.textContent = message(oversized ? 'overflow' : 'hard');
            error.tabIndex = -1;
            error.focus();
        } else if (!validateScores()) event.preventDefault();
    });
    form.querySelector('.dataset-settings').addEventListener('change', updateSettings);
    updateSettings();
    refreshRows();
    if (!body.rows.length && files.size && !form.querySelector('.errorlist') && !generator) fillCases();
}());
