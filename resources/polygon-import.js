(function () {
    'use strict';

    const input = document.getElementById('id_package');
    const form = input.form;
    const panel = form.querySelector('.polygon-languages');
    const rows = document.getElementById('statement-languages');
    const template = document.getElementById('language-template');
    const total = form.elements['statements-TOTAL_FORMS'];
    const tutorial = form.elements.main_tutorial_language;
    const status = document.getElementById('polygon-status');
    const error = document.getElementById('polygon-error');
    const languageError = document.getElementById('language-error');
    const slots = Number(panel.dataset.slots);
    const submit = form.querySelector('[type=submit]');
    const messages = document.getElementById('polygon-messages').content;
    const defaults = new Map([['english', 'en'], ['vietnamese', 'vi']]);
    let lastRows = Array.from(rows.children);
    let lastTutorial = tutorial.value;
    let reading = false;

    function report(element, key) {
        element.hidden = !key;
        element.textContent = key ? messages.querySelector('[data-message="' + key + '"]').textContent : '';
    }

    function validateMapping() {
        document.getElementById('mapping-error')?.remove();
        const used = new Set();
        const sources = new Set();
        let invalid;
        for (const row of rows.children) {
            const source = row.querySelector('input');
            const target = row.querySelector('select');
            source.required = Boolean(target.value);
            target.required = source.readOnly || Boolean(source.value.trim());
            for (const [field, values] of [[source, sources], [target, used]]) {
                const value = field.value.trim();
                const duplicate = value && values.has(value);
                if (field.getAttribute('aria-describedby') === languageError.id) {
                    field.removeAttribute('aria-invalid');
                    field.removeAttribute('aria-describedby');
                }
                field.setCustomValidity(duplicate ? messages.querySelector('[data-message="duplicate"]').textContent : '');
                if (duplicate && !invalid) invalid = field;
                if (value) values.add(value);
            }
        }
        if (!invalid && used.size && used.size === sources.size && !used.has(panel.dataset.default)) {
            invalid = rows.querySelector('select');
            invalid.setCustomValidity(messages.querySelector('[data-message="main"]').textContent);
        }
        languageError.hidden = !invalid;
        if (invalid) {
            invalid.setAttribute('aria-invalid', 'true');
            invalid.setAttribute('aria-describedby', languageError.id);
            languageError.textContent = invalid.validationMessage;
        }
    }

    function languageRow(index) {
        const row = template.content.cloneNode(true);
        for (const element of row.querySelectorAll('[name], [id], [for]')) {
            for (const key of ['name', 'id', 'for']) {
                if (element.hasAttribute(key)) element.setAttribute(key, element.getAttribute(key).replace('__prefix__', index));
            }
        }
        return row;
    }

    function rememberLanguages() {
        if (rows.children.length) lastRows = Array.from(rows.children);
        const current = form.elements.main_tutorial_language;
        if (!current.closest('.form-field').hidden) lastTutorial = current.value;
    }

    function manualEntry() {
        rememberLanguages();
        panel.hidden = false;
        rows.replaceChildren(...lastRows);
        for (const field of rows.querySelectorAll('input')) field.readOnly = false;
        for (let index = lastRows.length; index < slots; index++) rows.append(languageRow(index));
        total.value = rows.children.length;
        const current = form.elements.main_tutorial_language;
        if (current !== tutorial) current.replaceWith(tutorial);
        tutorial.value = lastTutorial;
        tutorial.closest('.form-field').hidden = false;
        validateMapping();
    }

    function updateLanguages(statements, tutorials) {
        rememberLanguages();
        const previous = new Map(lastRows.map(row => [
            row.querySelector('input').value.trim(), row.querySelector('select').value
        ]));
        const count = statements.length > 1 ? statements.length : 0;
        const fragment = document.createDocumentFragment();
        for (let index = 0; index < count; index++) {
            const row = languageRow(index);
            const language = statements[index];
            const source = row.querySelector('input');
            const target = row.querySelector('select');
            source.value = language;
            source.readOnly = true;
            target.required = true;
            target.value = previous.get(language) ?? defaults.get(language.toLowerCase()) ?? '';
            fragment.appendChild(row);
        }
        rows.replaceChildren(fragment);
        total.value = count;
        const current = form.elements.main_tutorial_language;
        const group = current.closest('.form-field');
        if (tutorials.length > 1) {
            const select = document.createElement('select');
            select.id = current.id;
            select.name = current.name;
            for (const language of tutorials) select.add(new Option(language, language));
            if (tutorials.includes(lastTutorial)) select.value = lastTutorial;
            current.replaceWith(select);
        } else {
            current.replaceWith(tutorial);
            tutorial.value = '';
        }
        group.hidden = tutorials.length <= 1;
        panel.hidden = !count && group.hidden;
        panel.open = !panel.hidden;
        validateMapping();
    }

    // A small ZIP can still contain a very large XML or JSON file. Fall back to
    // the native form without decompressing the whole entry in the browser.
    function metadata(entry) {
        if (!entry) throw new Error();
        return new Promise((resolve, reject) => {
            const stream = entry.internalStream('string');
            let text = '';
            stream.on('data', chunk => {
                if (text.length + chunk.length > 2 * 1024 * 1024) {
                    stream.pause();
                    resolve(null);
                } else {
                    text += chunk;
                }
            });
            stream.on('error', reject);
            stream.on('end', () => resolve(text));
            stream.resume();
        });
    }

    async function inspect(zip) {
        const xml = await metadata(zip.file('problem.xml'));
        if (xml === null) return null;
        const doc = new DOMParser().parseFromString(xml, 'application/xml');
        if (doc.documentElement.nodeName !== 'problem' || doc.querySelector('parsererror')) throw new Error();
        const statements = [];
        const tutorials = [];
        for (const item of doc.querySelectorAll('statement[type="application/x-tex"]')) {
            const language = item.getAttribute('language') || 'unknown';
            if (statements.includes(language) || language.length > 100) throw new Error();
            const path = item.getAttribute('path');
            if (!path) throw new Error();
            if (statements.length === slots) throw new RangeError();
            const text = await metadata(zip.file(path.slice(0, path.lastIndexOf('/') + 1) + 'problem-properties.json'));
            if (text === null) return null;
            const properties = JSON.parse(text);
            if (!properties || typeof properties !== 'object' || Array.isArray(properties)) throw new Error();
            statements.push(language);
            if (typeof properties.tutorial === 'string' && properties.tutorial) tutorials.push(language);
        }
        return {statements, tutorials};
    }

    input.addEventListener('change', async () => {
        const file = input.files[0];
        document.getElementById(input.id + '-error')?.remove();
        report(error);
        input.removeAttribute('aria-invalid');
        input.removeAttribute('aria-describedby');
        reading = submit.disabled = Boolean(file);
        report(status, file && 'loading');
        if (!file) return manualEntry();
        try {
            const zip = await previewArchive(file);
            if (file !== input.files[0]) return;
            const data = zip && await inspect(zip);
            if (file !== input.files[0]) return;
            if (!data) {
                manualEntry();
                panel.open = true;
                report(status, 'manual');
                return;
            }
            updateLanguages(data.statements, data.tutorials);
            report(status, 'ready');
        } catch (exception) {
            if (file !== input.files[0]) return;
            manualEntry();
            input.value = '';
            input.setAttribute('aria-invalid', 'true');
            input.setAttribute('aria-describedby', error.id);
            report(status);
            report(error, exception instanceof RangeError ? 'unsupported' : 'invalid');
        } finally {
            if (!input.files.length || file === input.files[0]) reading = submit.disabled = false;
        }
    });

    rows.addEventListener('input', validateMapping);
    panel.addEventListener('invalid', () => { panel.open = true; }, true);
    form.addEventListener('submit', event => {
        if (reading) event.preventDefault();
    });
}());
