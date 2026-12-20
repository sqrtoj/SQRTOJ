(function () {
    'use strict';

    const narrow = window.matchMedia('(max-width: 680px)');
    const sidebar = window.matchMedia('(min-width: 1000px)');

    function searchKey(value) {
        return value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').trim();
    }

    function directorySearch(directory) {
        const input = directory.querySelector('input[type=search]');
        if (!input) return;
        const empty = directory.querySelector('.directory-empty');
        const groups = Array.from(directory.querySelectorAll('section'), section => ({
            section,
            rows: Array.from(section.querySelectorAll('li'), row => ({
                row,
                key: searchKey([section.querySelector('h2').textContent, row.dataset.model,
                    row.firstElementChild.textContent].join(' ')),
            })),
        }));

        function filter() {
            const terms = searchKey(input.value).split(/\s+/);
            for (const {section, rows} of groups) {
                for (const {row, key} of rows) row.hidden = !terms.every(word => key.includes(word));
                section.hidden = rows.every(item => item.row.hidden);
            }
            empty.hidden = groups.some(group => !group.section.hidden);
        }

        input.parentElement.hidden = false;
        input.addEventListener('input', filter);
        input.addEventListener('keydown', event => {
            if (event.isComposing) return;
            if (event.key === 'Escape' && input.value) {
                event.preventDefault();
                input.value = '';
                filter();
            } else if (event.key === 'Enter' || event.key === 'ArrowDown') {
                const first = directory.querySelector('li:not([hidden]) a');
                if (!first) return;
                event.preventDefault();
                if (event.key === 'Enter') first.click();
                else first.focus();
            }
        });
        empty.querySelector('button').addEventListener('click', () => {
            input.value = '';
            filter();
            input.focus();
        });
        filter();
    }

    function keepFieldVisible(area) {
        const key = area.querySelector('tbody th');
        if (!key) return;
        area.addEventListener('focusin', event => {
            const cell = event.target.closest('td, th');
            if (!cell || area.scrollWidth <= area.clientWidth) return;
            if (cell.cellIndex < key.cellIndex) {
                area.scrollLeft = 0;
                return;
            }
            if (cell.cellIndex === key.cellIndex) return;
            const bounds = event.target.getBoundingClientRect();
            const left = key.getBoundingClientRect().right;
            const right = area.getBoundingClientRect().right;
            if (bounds.left < left) area.scrollLeft -= Math.ceil(left - bounds.left);
            else if (bounds.right > right) area.scrollLeft += Math.ceil(bounds.right - right);
        });
    }

    function choiceSearch(label) {
        const menu = label.closest('details');
        const input = label.querySelector('input');
        const empty = menu.querySelector('.choice-empty');
        const panel = label.parentElement;
        const choices = Array.from(menu.querySelectorAll('li'), item => ({
            item,
            key: searchKey(item.textContent),
        }));

        function filter() {
            const terms = searchKey(input.value).split(/\s+/);
            for (const {item, key} of choices) item.hidden = !terms.every(term => key.includes(term));
            empty.hidden = choices.some(choice => !choice.item.hidden);
            panel.scrollTop = 0;
        }
        function clear() {
            input.value = '';
            filter();
            if (menu.open) input.focus();
        }
        label.hidden = false;
        input.addEventListener('input', filter);
        empty.querySelector('button').addEventListener('click', clear);
        menu.addEventListener('toggle', () => {
            // A queued opening event can arrive after the first keystroke.
            if (!menu.open) clear();
            else if (document.activeElement === menu.querySelector('summary')) input.focus();
        });
        menu.addEventListener('keydown', event => {
            if (event.isComposing) return;
            if (event.key === 'Escape' && input.value) {
                event.preventDefault();
                clear();
            } else if (event.target === input && ['ArrowDown', 'Enter'].includes(event.key)) {
                event.preventDefault();
                const first = menu.querySelector('li:not([hidden]) a');
                if (first) first.focus();
            }
        });
    }

    function disclosures() {
        const menus = document.querySelectorAll('.staff-menu, .staff-account, .list-filter, .section-picker');

        function closeOthers(target) {
            for (const menu of menus) {
                if (!menu.open || menu.contains(target) || (menu.matches('.section-picker') && sidebar.matches)) continue;
                menu.open = false;
            }
        }

        for (const menu of menus) {
            menu.addEventListener('toggle', () => {
                if (!menu.open || (menu.matches('.section-picker') && sidebar.matches)) return;
                closeOthers(menu);
                if (menu.matches('.staff-menu')) menu.querySelector('input[type=search]')?.focus();
                if (menu.matches('.list-filter') && !narrow.matches) {
                    const panel = menu.querySelector('.menu-panel');
                    panel.style.removeProperty('left');
                    panel.style.removeProperty('right');
                    if (panel.getBoundingClientRect().right > document.documentElement.clientWidth) {
                        panel.style.left = 'auto';
                        panel.style.right = '0';
                    }
                }
            });
            menu.addEventListener('keydown', event => {
                if (event.isComposing || event.key !== 'Escape' || event.defaultPrevented || !menu.open) return;
                if (menu.matches('.section-picker') && sidebar.matches) return;
                event.preventDefault();
                menu.open = false;
                menu.querySelector('summary').focus();
            });
        }
        document.addEventListener('click', event => closeOthers(event.target));
        document.addEventListener('focusin', event => closeOthers(event.target));
    }

    function submissionFilters(toggle) {
        const filters = document.getElementById(toggle.getAttribute('aria-controls'));
        let expanded = filters.hasAttribute('data-active');

        function sync() {
            const moveFocus = !narrow.matches && toggle === document.activeElement;
            if (filters.contains(document.activeElement) || moveFocus) expanded = true;
            filters.hidden = narrow.matches && !expanded;
            toggle.setAttribute('aria-expanded', String(!filters.hidden));
            toggle.hidden = !narrow.matches;
            if (moveFocus) filters.querySelector('select').focus();
        }
        toggle.addEventListener('click', () => {
            expanded = !expanded;
            sync();
        });
        filters.addEventListener('keydown', event => {
            if (!narrow.matches || event.key !== 'Escape' || event.defaultPrevented) return;
            toggle.focus();
            expanded = false;
            sync();
        });
        narrow.addEventListener('change', sync);
        sync();
    }

    function sectionPicker(picker) {
        const form = picker.closest('form');
        const list = picker.querySelector('ol');
        const targets = Array.from(form.querySelectorAll(':scope > div > fieldset, :scope > div > .inline-group'));
        if (targets.length < 2) return;
        const links = targets.map((section, index) => {
            const heading = section.querySelector(':scope > h2, :scope > fieldset > h2, :scope > .tabular > fieldset > h2');
            const link = document.createElement('a');
            if (!section.id) section.id = 'staff-section-' + index;
            section.tabIndex = -1;
            link.href = '#' + section.id;
            link.textContent = heading ? heading.textContent.trim() : picker.dataset.general;
            if (section.querySelector('.errorlist')) {
                link.classList.add('invalid');
                link.textContent += ' (!)';
            }
            link.addEventListener('click', event => {
                if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                if (!sidebar.matches) picker.open = false;
                if (section.classList.contains('collapsed')) section.querySelector('.collapse-toggle')?.click();
                section.focus({preventScroll: true});
            });
            list.appendChild(document.createElement('li')).appendChild(link);
            return link;
        });
        picker.hidden = false;

        function fitPicker() {
            const hasFocus = picker.contains(document.activeElement);
            picker.open = sidebar.matches;
            if (hasFocus) (sidebar.matches ? links[0] : picker.querySelector('summary')).focus();
        }
        sidebar.addEventListener('change', fitPicker);
        fitPicker();
        if (!window.IntersectionObserver) return;
        const visible = new Set();
        const observer = new IntersectionObserver(entries => {
            for (const entry of entries) {
                if (entry.isIntersecting) visible.add(entry.target);
                else visible.delete(entry.target);
            }
            const active = targets.findIndex(section => visible.has(section));
            if (active < 0) return;
            links.forEach((link, index) => {
                if (index === active) link.setAttribute('aria-current', 'location');
                else link.removeAttribute('aria-current');
            });
        }, {rootMargin: '0px 0px -45% 0px'});
        targets.forEach(section => observer.observe(section));
    }

    function selectionControls(form) {
        const submit = form.querySelector('button[name=index]');
        if (!submit) return;
        const select = form.querySelector('select[name=action]');
        if (select.options[0]?.value === '') select.options[0].textContent = document.body.dataset.action;
        const all = form.querySelector('#action-toggle');
        const counter = form.querySelector('.action-counter');
        if (!all || !counter) return;
        counter.setAttribute('role', 'status');
        const rows = form.querySelectorAll('.action-select');
        function sync() {
            const count = form.querySelectorAll('.action-select:checked').length;
            all.indeterminate = count > 0 && count < rows.length;
            submit.disabled = !count || !select.value;
        }
        form.addEventListener('change', sync);
        form.addEventListener('click', event => {
            if (event.target.closest('.clear a, .question a')) sync();
        });
        window.addEventListener('pageshow', sync);
        sync();
    }

    function confirmation(form, button, hasDraft) {
        if (form.id === 'empty-action-form') {
            if (!button || !button.hasAttribute('formaction')) return false;
            const action = button.getAttribute('aria-label') || button.textContent.trim();
            const target = document.querySelector('main h1').textContent.trim();
            const prompt = button.dataset.confirm || form.dataset.confirm;
            const warning = hasDraft() ? '\n' + form.dataset.discard : '';
            return window.confirm(action + ' · ' + target + '\n' + prompt + warning);
        }
        if (form.id === 'changelist-form' && button?.name === 'index') {
            const selected = form.querySelector('select[name=action] option:checked');
            const count = form.querySelector('.all:not(.hidden), .action-counter:not(.hidden)');
            return !!selected?.value && window.confirm(selected.textContent + '\n' +
                (count ? count.textContent : '') + '\n' + button.dataset.confirm);
        }
        return true;
    }

    function editSnapshot(form) {
        // Ace and Select2 mirror their values into the original fields. Keep this in memory only.
        const values = Array.from(new FormData(form), ([key, value]) => [
            key, value instanceof File ? [value.name, value.size, value.name ? value.lastModified : 0] : value,
        ]);
        // Django's dual-list widget selects the chosen options only on submit.
        form.querySelectorAll('.selector-chosen select').forEach(select => {
            values.push([select.name, Array.from(select.options, option => option.value)]);
        });
        return JSON.stringify(values);
    }

    function protectForms() {
        const warning = document.getElementById('staff-offline');
        const pending = new Set();
        const edit = document.querySelector('.change-form #content-main > form[method=post]');
        const independent = document.getElementById('empty-action-form');
        let baseline;
        const hasDraft = () => baseline !== undefined && baseline !== editSnapshot(edit);
        if (edit) {
            window.addEventListener('load', () => {
                const ready = () => { baseline = editSnapshot(edit); };
                if (window.django?.jQuery) window.django.jQuery(ready);
                else ready();
            });
            window.addEventListener('beforeunload', event => {
                if (pending.has(edit) || pending.has(independent) || !hasDraft()) return;
                event.preventDefault();
                event.returnValue = '';
            });
        }
        window.addEventListener('online', () => { warning.hidden = true; });
        window.addEventListener('pageshow', () => pending.clear());
        document.addEventListener('submit', event => {
            const form = event.target;
            if (form.method !== 'post' || event.defaultPrevented) return;
            if (!navigator.onLine) {
                event.preventDefault();
                warning.hidden = false;
                warning.tabIndex = -1;
                warning.focus();
                return;
            }
            if (pending.has(form) || !confirmation(form, event.submitter, hasDraft)) {
                event.preventDefault();
                return;
            }
            pending.add(form);
            // A download or a cancelled navigation leaves this page in place.
            window.setTimeout(() => pending.delete(form), 1500);
        });
    }

    function labelFields() {
        document.querySelectorAll('div.form-row:not(:has(.fieldBox)), .fieldBox, .tabular td').forEach((row, index) => {
            const errors = row.querySelector('.errorlist');
            const help = row.querySelector('div.help');
            const describedBy = [];
            if (errors) describedBy.push(errors.id ||= 'staff-error-' + index);
            if (help) describedBy.push(help.id ||= 'staff-help-' + index);
            if (!describedBy.length) return;
            row.querySelectorAll('input[name]:not([type=hidden]), textarea[name], select[name]').forEach(field => {
                if (errors) field.setAttribute('aria-invalid', 'true');
                const existing = field.getAttribute('aria-describedby');
                field.setAttribute('aria-describedby', [existing, ...describedBy].filter(Boolean).join(' '));
            });
        });
        const firstError = document.querySelector('.errornote:not([hidden]), .errorlist');
        if (firstError) {
            firstError.tabIndex = -1;
            firstError.focus();
        }
    }

    function labelWidgets(root) {
        root.querySelectorAll('.datetime input').forEach(input => {
            const label = input.closest('.form-row')?.querySelector('label');
            const part = input.previousSibling?.textContent.trim();
            if (label && part) input.setAttribute('aria-label', label.textContent.trim() + ' ' + part);
        });
        root.querySelectorAll('.datetimeshortcuts a').forEach(link => {
            const title = link.firstElementChild?.title;
            if (title) link.setAttribute('aria-label', title);
        });
        root.querySelectorAll('.tabular td :is(input[name]:not([type=hidden]), select[name], textarea[name])').forEach(input => {
            if (input.labels?.length) return;
            const cell = input.closest('td');
            const header = cell.closest('table').tHead?.rows[0];
            if (!header) return;
            const titles = Array.from(header.cells).flatMap(th => Array(th.colSpan).fill(th.textContent.trim()));
            if (titles[cell.cellIndex]) {
                input.setAttribute('aria-label', titles[cell.cellIndex] + ' · ' + cell.parentNode.rowIndex);
            }
        });
        root.querySelectorAll('.selector .filtered').forEach(select => {
            select.setAttribute('aria-label', select.parentNode.querySelector('h2').textContent.trim());
        });
        root.querySelectorAll('.selector-filter input').forEach(input => {
            input.setAttribute('aria-label', input.parentNode.querySelector('[title]').title);
        });
        window.labelSelectFields?.(root);
        const hint = document.querySelector('.section-picker')?.dataset.multiHelp;
        if (hint) {
            root.querySelectorAll('.form-row:has(select.django-select2[multiple], .selector) div.help').forEach(help => {
                const tail = help.lastChild;
                if (!tail || tail.nodeType !== Node.TEXT_NODE || !tail.data.endsWith(hint)) return;
                tail.data = tail.data.slice(0, -hint.length).trimEnd();
                if (!help.textContent.trim()) help.hidden = true;
            });
        }
    }

    function enhanceWidgets() {
        document.querySelectorAll('[data-regenerate]').forEach(button => {
            const input = document.getElementById(button.dataset.regenerate);
            if (!input || !window.crypto?.getRandomValues) return;
            button.hidden = false;
            button.addEventListener('click', () => {
                if (input.value && !window.confirm(button.dataset.confirm)) return;
                const bytes = window.crypto.getRandomValues(new Uint8Array(75));
                input.value = btoa(String.fromCharCode(...bytes));
                input.dispatchEvent(new Event('input', {bubbles: true}));
                input.focus();
            });
        });
        document.querySelectorAll('.tabular.inline-related, #change-history').forEach(element => {
            const region = element.matches('table') ? element.parentElement : element;
            region.classList.add('table-scroll');
            region.tabIndex = 0;
            region.setAttribute('role', 'region');
            region.setAttribute('aria-label', (region.querySelector('h2') || document.querySelector('h1')).textContent);
        });
        const jquery = window.django?.jQuery;
        if (!jquery) return labelWidgets(document);
        // Select2 is initialised by jQuery ready, which can run after the load event.
        jquery(() => {
            labelWidgets(document);
            navigationTree();
        });
        jquery(document).on('formset:added', (event, row) => {
            const group = row[0].closest('.inline-group');
            if (!group) return;
            labelWidgets(group);
            row[0].querySelector('input:not([type=hidden], [disabled]), .select2-selection, select:not(.select2-hidden-accessible)')?.focus();
        });
        jquery(document).on('formset:removed', (event, row, prefix) => {
            const group = document.getElementById(prefix + '-group');
            if (!group) return;
            queueMicrotask(() => {
                labelWidgets(group);
                group.querySelector('.add-row a')?.focus();
            });
        });
    }

    function navigationTree() {
        const tree = document.querySelector('.model-navigationbar #result_list');
        if (!tree) return;
        // MPTT also handles Enter on the row. A focused control must keep its own action.
        const sync = button => button.setAttribute('aria-expanded', String(!button.classList.contains('closed')));
        const observer = new MutationObserver(changes => changes.forEach(change => sync(change.target)));
        tree.querySelectorAll('button.tree-node.children').forEach(button => {
            sync(button);
            observer.observe(button, {attributes: true, attributeFilter: ['class']});
        });
        tree.querySelectorAll('tbody button, tbody a').forEach(control => {
            control.addEventListener('keydown', event => event.stopPropagation());
        });
    }

    function contestOrder(status) {
        const table = document.querySelector('#contest_problems-group table');
        if (!table) return;
        const originals = () => Array.from(table.querySelectorAll('tr.has_original'));
        const order = row => row.querySelector('input[name$="-order"]');
        const deleted = row => !!row.querySelector('input[name$="-DELETE"]:checked');
        const active = () => originals().filter(row => !deleted(row));

        function sync() {
            const rows = active();
            for (const row of originals()) {
                const index = rows.indexOf(row);
                const problem = row.querySelector('select[name$="-problem"] option:checked')?.textContent;
                for (const button of row.querySelectorAll('.drag button')) {
                    const direction = Number(button.dataset.direction);
                    const label = direction < 0 ? status.dataset.up : status.dataset.down;
                    button.title = problem ? label + ' · ' + problem : label;
                    button.setAttribute('aria-label', button.title);
                    button.setAttribute('aria-disabled', String(index < 0 || !rows[index + direction]));
                }
            }
            // The sortable formset appends new problems on the server when first saved.
            table.querySelectorAll('tr.form-row:not(.has_original, .empty-form) .drag').forEach(cell => {
                cell.textContent = status.dataset.new;
            });
        }

        function reordered(row) {
            originals().forEach((item, index) => {
                const field = order(item);
                if (field) field.value = index + 1;
            });
            const rows = active();
            if (rows.includes(row)) status.textContent = status.dataset.position + ' ' +
                (rows.indexOf(row) + 1) + ' / ' + rows.length;
            sync();
            labelWidgets(table);
        }

        function move(row, direction, button) {
            const rows = active();
            const next = rows[rows.indexOf(row) + direction];
            if (!next || deleted(row)) return;
            if (direction < 0) next.before(row);
            else next.after(row);
            reordered(row);
            button.focus();
        }

        originals().forEach(row => {
            const cell = row.querySelector('.drag');
            if (!cell || !order(row)) return;
            cell.textContent = '';
            for (const direction of [-1, 1]) {
                const button = document.createElement('button');
                button.type = 'button';
                button.dataset.direction = direction;
                button.textContent = direction === -1 ? '↑' : '↓';
                button.addEventListener('click', () => move(row, direction, button));
                cell.appendChild(button);
            }
        });
        const jquery = window.django?.jQuery;
        if (jquery) {
            jquery(table).on('sortstop', (event, ui) => reordered(ui.item[0]));
            jquery(table).on('change', 'select, input[name$="-DELETE"]', sync);
            jquery(document).on('formset:added', (event, row, prefix) => {
                if (prefix === 'contest_problems') sync();
            });
        }
        sync();
    }

    document.querySelectorAll('.staff-directory').forEach(directorySearch);
    document.querySelectorAll('.choice-search').forEach(choiceSearch);
    document.querySelectorAll(':is(.model-contest, .model-problem, .model-profile) .results').forEach(keepFieldVisible);
    document.querySelectorAll('.section-picker').forEach(sectionPicker);
    document.querySelectorAll('#toggle-filters').forEach(submissionFilters);
    document.querySelectorAll('#changelist-form').forEach(selectionControls);
    document.querySelectorAll('#contest-order').forEach(contestOrder);
    disclosures();
    protectForms();
    labelFields();
    window.addEventListener('load', enhanceWidgets);
}());
