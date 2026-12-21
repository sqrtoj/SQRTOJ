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
        const groups = Array.from(directory.querySelectorAll('.directory-group'), section => ({
            section,
            rows: Array.from(section.querySelectorAll('li'), row => ({
                row,
                key: searchKey([section.querySelector('h2').textContent, row.dataset.model,
                    row.firstElementChild.textContent].join(' ')),
            })),
        }));

        let opened;
        function filter() {
            const query = searchKey(input.value);
            const terms = query.split(/\s+/);
            if (query && !opened) opened = new Set(groups.filter(group => group.section.open));
            for (const group of groups) {
                const {section, rows} = group;
                for (const {row, key} of rows) row.hidden = !terms.every(word => key.includes(word));
                section.hidden = rows.every(item => item.row.hidden);
                if (opened) section.open = query ? !section.hidden : opened.has(group);
            }
            if (!query) opened = null;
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
                const first = directory.querySelector('.directory-group:not([hidden]) li:not([hidden]) a');
                if (!first) return;
                event.preventDefault();
                first.closest('details').open = true;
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

    function directoryShortcut() {
        const input = document.querySelector('main .directory-search input') ||
            document.querySelector('.staff-menu .directory-search input');
        if (!input) return;
        const menu = input.closest('.staff-menu');
        const hint = input.parentElement.querySelector('kbd');
        if (hint && navigator.platform.includes('Mac')) hint.textContent = '⌘ K';
        document.addEventListener('keydown', event => {
            if (event.defaultPrevented || event.isComposing || event.repeat || event.altKey || event.shiftKey ||
                !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k' ||
                event.target.closest('input, textarea, select, [contenteditable], .ace_editor, [role=dialog]')) return;
            event.preventDefault();
            if (menu) menu.open = true;
            input.focus();
            input.select();
        });
    }

    function tableNavigation(area, table, controls) {
        if (!table?.tHead || !controls) return;
        const [previous, next] = controls.querySelectorAll('button');

        // Submission rows reflow on phones. Only the sorting header scrolls in that layout.
        const header = table.tHead;
        const keys = header.querySelectorAll('.action-checkbox-column, .column-admin_user_admin, .column-code, ' +
            '.column-key, .column-id, .column-case_number');
        let viewport, pinned;

        function casePageWidth() {
            if (!pinned?.classList.contains('column-case_number')) return 0;
            return viewport.clientWidth - pinned.offsetWidth;
        }

        function updateButtons() {
            const end = viewport.scrollWidth - viewport.clientWidth;
            previous.setAttribute('aria-disabled', viewport.scrollLeft < 1);
            next.setAttribute('aria-disabled', viewport.scrollLeft >= end - 1);
        }

        function fit() {
            viewport = header.scrollWidth > header.clientWidth + 1 ? header : area;
            pinned = Array.from(keys).find(cell => getComputedStyle(cell).position === 'sticky');
            const overflow = viewport.scrollWidth > viewport.clientWidth + 1;
            if (!overflow && controls.contains(document.activeElement)) {
                const field = table.querySelector('tr:not(.empty-form) :is(a[href], button:enabled, ' +
                    'input:enabled:not([type=hidden]), .select2-selection, select:enabled:not(.select2-hidden-accessible))');
                (field || area.closest('.inline-group'))?.focus();
            }
            controls.hidden = !overflow;
            if (overflow && viewport === area) area.tabIndex = 0;
            else area.removeAttribute('tabindex');
            if (overflow && viewport.contains(document.activeElement)) keepFieldVisible(document.activeElement);
            updateButtons();
        }

        function shift(direction) {
            const page = casePageWidth();
            if (page > 0) {
                // After a partial swipe, stop at the next boundary in the chosen direction.
                const round = direction > 0 ? Math.floor : Math.ceil;
                const current = round((viewport.scrollLeft + direction) / page);
                viewport.scrollLeft = (current + direction) * page;
            } else {
                const width = viewport.clientWidth - (pinned ? pinned.offsetWidth : 0);
                viewport.scrollLeft += direction * Math.max(next.offsetWidth, width - next.offsetWidth);
            }
            // A second key press can precede the browser's next scroll event.
            updateButtons();
        }

        function keepFieldVisible(field) {
            const cell = field.closest('td, th');
            if (controls.hidden || !cell || !viewport.contains(cell)) return;
            if (pinned && cell.cellIndex <= pinned.cellIndex) {
                // Returning to the first control by keyboard should also reveal the first sort key.
                if (cell.cellIndex < pinned.cellIndex || (field.id === 'action-toggle' && field.matches(':focus-visible'))) {
                    viewport.scrollLeft = 0;
                }
                return;
            }
            const bounds = field.getBoundingClientRect();
            const edges = viewport.getBoundingClientRect();
            const left = edges.left + (pinned ? pinned.offsetWidth : 0);
            if (bounds.left >= left && bounds.right <= edges.right) return;
            const page = casePageWidth();
            if (page > 0) {
                // A minimal scroll can snap back and leave the focused input off screen.
                const offset = viewport.scrollLeft + bounds.left - left;
                viewport.scrollLeft = Math.floor(offset / page) * page;
            } else if (bounds.left < left) viewport.scrollLeft -= Math.ceil(left - bounds.left);
            else if (bounds.right > edges.right) viewport.scrollLeft += Math.ceil(bounds.right - edges.right);
        }

        previous.addEventListener('click', () => shift(-1));
        next.addEventListener('click', () => shift(1));
        area.addEventListener('focusin', event => keepFieldVisible(event.target));
        area.addEventListener('scroll', updateButtons, {passive: true});
        header.addEventListener('scroll', updateButtons, {passive: true});
        const observer = new ResizeObserver(fit);
        observer.observe(area);
        observer.observe(table);
        observer.observe(header);
        fit();
    }

    function exactMeasurements(area) {
        // Keep the native value intact, including precision beyond the width of the field.
        const value = document.createElement('small');
        value.className = 'exact-value';
        value.setAttribute('aria-hidden', 'true');

        function update() {
            const field = document.activeElement;
            if (area.contains(field) && field.type === 'number' && field.scrollWidth > field.clientWidth + 1) {
                value.textContent = field.value;
                field.after(value);
            } else {
                value.remove();
            }
        }

        area.addEventListener('focusin', update);
        area.addEventListener('input', update);
        area.addEventListener('focusout', () => value.remove());
        new ResizeObserver(update).observe(area);
    }

    function inlineNavigation(area) {
        const table = area.querySelector('table');
        const heading = area.querySelector('h2');
        const template = document.getElementById('inline-columns');
        if (!table || !heading || !template) return;
        // Leave the formset and its live controls in place when the columns scroll.
        const bar = document.createElement('div');
        bar.className = 'inline-heading';
        const controls = template.content.firstElementChild.cloneNode(true);
        table.id ||= area.closest('.inline-group').id + '-table';
        controls.querySelectorAll('button').forEach(button => button.setAttribute('aria-controls', table.id));
        area.before(bar);
        bar.append(heading, controls);
        area.setAttribute('role', 'region');
        area.setAttribute('aria-label', heading.textContent.trim());
        tableNavigation(area, table, controls);
        if (table.querySelector('.column-case_number')) exactMeasurements(area);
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
        const menus = document.querySelectorAll('.staff-menu, .staff-account, .list-filter, .section-picker, .save-options');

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
        let current;

        function mark(section) {
            if (!section || section === current) return;
            if (current) links[targets.indexOf(current)].removeAttribute('aria-current');
            links[targets.indexOf(section)].setAttribute('aria-current', 'location');
            current = section;
        }

        function visit(section) {
            if (section.classList.contains('collapsed')) section.querySelector('.collapse-toggle')?.click();
            section.focus({preventScroll: true});
        }

        const links = targets.map((section, index) => {
            const heading = section.querySelector(':scope > h2, :scope > fieldset > h2, :scope > .tabular > fieldset > h2');
            const link = document.createElement('a');
            if (!section.id) section.id = 'staff-section-' + index;
            section.tabIndex = -1;
            link.href = '#' + section.id;
            link.textContent = heading ? heading.textContent.trim() : picker.dataset.general;
            if (!heading && section.matches('fieldset')) {
                const title = document.createElement('h2');
                title.textContent = link.textContent;
                section.prepend(title);
            }
            if (section.querySelector('.errorlist')) {
                link.classList.add('invalid');
                link.textContent += ' (!)';
            }
            link.addEventListener('click', event => {
                if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                if (!sidebar.matches) picker.open = false;
                visit(section);
            });
            section.addEventListener('focusin', () => mark(section));
            list.appendChild(document.createElement('li')).appendChild(link);
            return link;
        });
        picker.hidden = false;

        function fitPicker() {
            const hasFocus = picker.contains(document.activeElement);
            picker.open = sidebar.matches;
            const selected = list.querySelector('[aria-current]') || links[0];
            if (hasFocus) (sidebar.matches ? selected : picker.querySelector('summary')).focus();
        }
        function followHash() {
            const section = targets.find(target => '#' + target.id === location.hash);
            if (!section) return;
            visit(section);
            // On phones history can restore the menu's scroll position, far above the section.
            requestAnimationFrame(() => {
                if (document.activeElement === section) section.scrollIntoView();
            });
        }
        sidebar.addEventListener('change', fitPicker);
        fitPicker();
        window.addEventListener('hashchange', followHash);
        if (!form.querySelector('.errornote')) followHash();
        if (!window.IntersectionObserver) return;
        // Several short sections can share the same final scroll position.
        // Prefer the one being edited until it leaves the viewport.
        const visible = new Set();
        const observer = new IntersectionObserver(entries => {
            for (const entry of entries) {
                if (entry.isIntersecting) visible.add(entry.target);
                else visible.delete(entry.target);
            }
            const focused = targets.find(section => visible.has(section) && section.contains(document.activeElement));
            mark(focused || targets.find(section => visible.has(section)));
        }, {rootMargin: '-1px 0px 0px'});
        targets.forEach(section => observer.observe(section));
    }

    function groupSaves(row) {
        // A wrapped footer can cover the next field when users enlarge the text.
        const save = row.querySelector('input[name=_save]');
        if (save) {
            new ResizeObserver(([entry]) => {
                row.toggleAttribute('data-wrapped', entry.contentRect.height > save.offsetHeight + 1);
            }).observe(row);
        }
        const template = document.getElementById('save-options');
        const options = row.querySelectorAll('input:is([name=_continue], [name=_saveasnew], [name=_addanother])');
        if (!template || !options.length) return;
        const menu = template.content.firstElementChild.cloneNode(true);
        const summary = menu.querySelector('summary');
        const compact = window.matchMedia('(max-width: 820px)');
        const remove = row.querySelector('.deletelink-box');
        if (remove) row.append(remove);
        options[0].before(menu);

        function fit() {
            const focus = document.activeElement;
            menu.hidden = !compact.matches;
            menu.open = false;
            if (compact.matches) {
                menu.querySelector('.menu-panel').append(...options);
                if (Array.from(options).includes(focus)) summary.focus();
            } else {
                menu.after(...options);
                if (focus === summary) options[0].focus();
                else if (Array.from(options).includes(focus)) focus.focus();
            }
        }
        compact.addEventListener('change', fit);
        fit();
    }

    function selectionControls(form) {
        const submit = form.querySelector('button[name=index]');
        if (!submit) return;
        const select = form.querySelector('select[name=action]');
        if (select.options[0]?.value === '') select.options[0].textContent = document.body.dataset.action;
        const all = form.querySelector('#action-toggle');
        const counter = form.querySelector('.action-counter');
        if (!all) return;
        counter?.setAttribute('role', 'status');
        const rows = form.querySelectorAll('.action-select');
        const actions = submit.closest('.actions');
        function sync() {
            const count = form.querySelectorAll('.action-select:checked').length;
            all.indeterminate = count > 0 && count < rows.length;
            submit.disabled = !count || !select.value;
            if (!count && actions.contains(document.activeElement)) all.focus();
            actions.hidden = !count;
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
        const data = new FormData(form);
        // Django replaces a multiple select with two lists on load. Only the
        // membership of the chosen list matters, never highlights or order.
        form.querySelectorAll('select.selectfilter, select.selectfilterstacked, .selector select').forEach(select => {
            data.delete(select.name);
            if (select.closest('.selector-available')) return;
            const chosen = select.closest('.selector-chosen') ? select.options : select.selectedOptions;
            for (const value of Array.from(chosen, option => option.value).sort()) data.append(select.name, value);
        });
        return JSON.stringify(Array.from(data, ([key, value]) => [
            key, value instanceof File ? [value.name, value.size, value.name ? value.lastModified : 0] : value,
        ]));
    }

    function followVisibleField(form) {
        if (!window.IntersectionObserver) return;
        // Track the field before reflow. A user who scrolled away is reading another section.
        let field;
        const observer = new IntersectionObserver(entries => {
            for (const entry of entries) {
                if (entry.target === document.activeElement) field = entry.isIntersecting ? entry.target : null;
            }
        });
        form.addEventListener('focusin', ({target}) => {
            if (!target.matches('input, select, textarea, .select2-selection') ||
                    target.closest('.ace_editor, .submit-row, .select2-dropdown')) return;
            observer.observe(target);
        });
        form.addEventListener('focusout', () => {
            observer.disconnect();
            field = null;
        });
        window.addEventListener('resize', () => {
            if (!field || field !== document.activeElement) return;
            const bounds = field.getBoundingClientRect();
            const style = getComputedStyle(document.documentElement);
            const top = parseFloat(style.scrollPaddingTop) || 0;
            const bottom = window.innerHeight - (parseFloat(style.scrollPaddingBottom) || 0);
            // Only move the page. The table handles its own column stops.
            if (!bounds.height || bounds.height > bottom - top) return;
            if (bounds.top < top) window.scrollBy(0, Math.floor(bounds.top - top));
            else if (bounds.bottom > bottom) window.scrollBy(0, Math.ceil(bounds.bottom - bottom));
        });
    }

    function protectForms() {
        const warning = document.getElementById('staff-offline');
        const pending = new Map();
        const sending = form => pending.has(form) && !pending.get(form).defaultPrevented;
        const edit = document.querySelector('.change-form #content-main > form[method=post]');
        const independent = document.getElementById('empty-action-form');
        // The form is usable before images, Ace and Django's widgets finish loading.
        const rejected = edit && validationMessage(edit);
        const baseline = edit && !rejected && editSnapshot(edit);
        const hasDraft = () => edit && (Boolean(rejected) || baseline !== editSnapshot(edit));
        if (edit) {
            followVisibleField(edit);
            // Only pin saves for a draft. Avoid serializing the entire form on each keystroke.
            const updateSaves = () => {
                const pinned = edit.hasAttribute('data-edited');
                const changed = hasDraft();
                edit.toggleAttribute('data-edited', changed);
                const field = document.activeElement;
                if (changed && !pinned && edit.contains(field)) field.scrollIntoView({block: 'nearest'});
            };
            if (rejected) updateSaves();
            let pendingInput;
            const revealSaves = event => {
                if (!event.target.name) return;
                // Recheck a possible undo immediately, even before change or blur.
                if (event.type === 'input' && edit.hasAttribute('data-edited') &&
                        event.target.value !== event.target.defaultValue) {
                    pendingInput = event.target;
                    return;
                }
                pendingInput = null;
                updateSaves();
            };
            edit.addEventListener('input', revealSaves);
            edit.addEventListener('reset', () => queueMicrotask(updateSaves));
            // Undo before blur can suppress change. Ace also mirrors its edits silently.
            edit.addEventListener('focusout', event => {
                const editor = event.target.closest('.main-martor, .django-ace-editor, .django-ace-editor-fullscreen');
                if (pendingInput === event.target || (editor && !editor.contains(event.relatedTarget))) {
                    pendingInput = null;
                    updateSaves();
                }
            });
            const jquery = window.django?.jQuery;
            if (jquery) {
                jquery(edit).on('change', revealSaves);
                // Django updates the management fields after removing an inline.
                jquery(document).on('formset:added formset:removed', () => queueMicrotask(updateSaves));
            } else {
                edit.addEventListener('change', revealSaves);
            }
            // Moving options between Django's lists doesn't emit a change event.
            window.addEventListener('load', () => {
                edit.querySelectorAll('.selector-chosen select').forEach(select => {
                    new MutationObserver(updateSaves).observe(select, {childList: true});
                });
            }, {once: true});
            window.addEventListener('beforeunload', event => {
                if (sending(edit) || sending(independent) || !hasDraft()) return;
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
            if (sending(form) || !confirmation(form, event.submitter, hasDraft)) {
                event.preventDefault();
                return;
            }
            pending.set(form, event);
            // A download or a cancelled navigation leaves this page in place.
            window.setTimeout(() => {
                if (pending.get(form) === event) pending.delete(form);
            }, 1500);
        });
    }

    function validationMessage(root) {
        // Django places a generic notice above the more useful field and non-field errors.
        for (const selector of ['.errorlist', '.errornote']) {
            for (const message of root.querySelectorAll(selector)) {
                if (message.textContent.trim() && !message.closest('[hidden], [inert], [aria-hidden=true], .empty-form') &&
                        message.getClientRects().length && getComputedStyle(message).visibility === 'visible') return message;
            }
        }
    }

    function focusCorrection() {
        const active = document.activeElement;
        if (active !== document.body && !active?.matches(':target:is(fieldset, .inline-group)')) return;
        const error = validationMessage(document);
        if (!error) return;
        const row = error.closest('.fieldBox, .form-row:not(tr), .tabular td');
        if (row) {
            for (const field of row.querySelectorAll('[aria-invalid=true][aria-describedby]')) {
                if (!field.getAttribute('aria-describedby').split(/\s+/).includes(error.id) ||
                        field.closest('[inert], [aria-hidden=true]') || field.disabled || !field.getClientRects().length) continue;
                field.focus();
                if (document.activeElement !== field) continue;
                if (error.compareDocumentPosition(field) & Node.DOCUMENT_POSITION_FOLLOWING) {
                    row.scrollIntoView({block: 'start', inline: 'nearest'});
                } else if (row.clientHeight < window.innerHeight) {
                    row.scrollIntoView({block: 'nearest', inline: 'nearest'});
                }
                return;
            }
        }
        error.tabIndex = -1;
        error.focus();
    }

    let descriptionIndex = 0;

    function labelFields(root) {
        root.querySelectorAll('div.form-row:not(:has(.fieldBox)), .fieldBox, .tabular td').forEach(row => {
            // Django clones the empty row and renumbers names, but not aria-describedby.
            if (row.closest('.empty-form')) return;
            const errors = row.querySelector(':scope > .errorlist');
            const group = row.matches('.aligned .form-row') ? row.querySelector(':scope > div') : row;
            const help = group?.querySelector(':scope > div.help');
            if (!errors && !help) return;
            const index = descriptionIndex++;
            const describedBy = [];
            if (errors) {
                describedBy.push(errors.id ||= 'staff-error-' + index);
                // Stacked choices and editors can be taller than the screen.
                const label = group?.querySelector(':scope > label');
                if (label && group.querySelector('.datetime, .selectfilter, .selectfilterstacked, .checklist, ' +
                        '.organization-picker, .main-martor, .django-ace-editor')) {
                    label.after(errors);
                } else if (group) {
                    group.insertBefore(errors, help);
                }
            }
            if (help) describedBy.push(help.id ||= 'staff-help-' + index);
            row.querySelectorAll('input[name]:not([type=hidden]), textarea[name], select[name], .organization-choices, ' +
                    '.organization-choices input[type=search], .checklist, .ace_text-input')
                .forEach(field => {
                    if (errors) field.setAttribute('aria-invalid', 'true');
                    const existing = field.getAttribute('aria-describedby');
                    const ids = new Set([...(existing || '').split(/\s+/), ...describedBy].filter(Boolean));
                    field.setAttribute('aria-describedby', Array.from(ids).join(' '));
                });
        });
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
            if (input.labels?.length && !input.closest('.inline-check, .paired-fields')) return;
            const cell = input.closest('td');
            const header = cell.closest('table').tHead?.rows[0];
            if (!header) return;
            const titles = Array.from(header.cells).flatMap(th => Array(th.colSpan).fill(th.textContent.trim()));
            if (!titles[cell.cellIndex]) return;
            const row = cell.parentNode;
            const identity = row.querySelector('.field-case_number')?.textContent.trim() || row.rowIndex;
            input.setAttribute('aria-label', titles[cell.cellIndex] + ' · ' + identity);
            // Give the checkbox a full hit area without enlarging its native glyph.
            if (input.type === 'checkbox' && !input.labels.length) {
                const label = document.createElement('label');
                label.className = 'inline-check';
                input.before(label);
                label.appendChild(input);
            }
        });
        root.querySelectorAll('.selector .filtered').forEach(select => {
            select.setAttribute('aria-label', select.parentNode.querySelector('h2').textContent.trim());
        });
        root.querySelectorAll('.selector-filter input').forEach(input => {
            input.setAttribute('aria-label', input.parentNode.querySelector('[title]').title);
            // SelectFilter2 renames the original select and creates a second list on load.
            const selector = input.closest('.selector');
            const available = selector.querySelector('.selector-available select');
            const chosen = selector.querySelector('.selector-chosen select');
            const label = selector.closest('.fieldBox, .form-row:not(tr)')?.querySelector('label');
            if (label && label.htmlFor + '_from' === available.id) label.htmlFor = available.id;
            const description = available.getAttribute('aria-describedby');
            if (description) {
                input.setAttribute('aria-describedby', description);
                chosen.setAttribute('aria-describedby', description);
            }
            if (available.hasAttribute('aria-invalid')) chosen.setAttribute('aria-invalid', available.getAttribute('aria-invalid'));
        });
        window.labelSelectFields?.(root);
        const hint = document.querySelector('.section-picker')?.dataset.multiHelp;
        if (hint) {
            const improved = '.form-row:has(select.django-select2[multiple], .selector, .organization-choices:not([hidden]))';
            root.querySelectorAll(improved + ' div.help').forEach(help => {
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
        document.querySelectorAll('.tabular.inline-related').forEach(inlineNavigation);
        const jquery = window.django?.jQuery;
        if (!jquery) {
            labelWidgets(document);
            focusCorrection();
            return;
        }
        // Select2 is initialised by jQuery ready, which can run after the load event.
        jquery(() => {
            labelWidgets(document);
            focusCorrection();
            navigationTree();
        });
        jquery(document).on('formset:added', (event, row) => {
            const group = row[0].closest('.inline-group');
            if (!group) return;
            labelFields(row[0]);
            labelWidgets(group);
            row[0].querySelector('input:not([type=hidden], [disabled]), .select2-selection, select:not(.select2-hidden-accessible)')?.focus();
        });
        jquery(document).on('formset:removed', (event, row, prefix) => {
            const group = document.getElementById(prefix + '-group');
            if (!group) return;
            queueMicrotask(() => {
                labelWidgets(group);
                const add = group.querySelector('.add-row a');
                const fallback = group.querySelector('.inline-related:not(.empty-form, .has_original) > details > summary');
                (add?.getClientRects().length ? add : fallback)?.focus();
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
        const initialRows = originals();
        const initialOrder = initialRows.map(row => order(row)?.value);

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
            // A saved contest can use zero-based or nonconsecutive order values.
            const saved = originals();
            const restored = saved.every((item, index) => item === initialRows[index]);
            saved.forEach((item, index) => {
                const field = order(item);
                if (field) field.value = restored ? initialOrder[index] : index + 1;
            });
            order(row)?.dispatchEvent(new Event('change', {bubbles: true}));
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

        initialRows.forEach(row => {
            const cell = row.querySelector('.drag');
            if (!cell || !order(row)) return;
            cell.textContent = '';
            for (const direction of [-1, 1]) {
                const button = document.createElement('button');
                button.type = 'button';
                button.dataset.direction = direction;
                const arrow = document.createElement('i');
                arrow.className = direction === -1 ? 'fa fa-arrow-up' : 'fa fa-arrow-down';
                arrow.setAttribute('aria-hidden', 'true');
                button.append(arrow);
                button.addEventListener('click', () => move(row, direction, button));
                cell.appendChild(button);
            }
        });
        const jquery = window.django?.jQuery;
        if (jquery) {
            // adminsortable2 renumbers the fields after firing sortstop.
            jquery(table).on('sortstop', (event, ui) => queueMicrotask(() => reordered(ui.item[0])));
            jquery(table).on('change', 'select, input[name$="-DELETE"]', sync);
            jquery(document).on('formset:added', (event, row, prefix) => {
                if (prefix === 'contest_problems') sync();
            });
        }
        sync();
    }

    document.querySelectorAll('.staff-directory').forEach(directorySearch);
    directoryShortcut();
    document.querySelectorAll('.choice-search').forEach(choiceSearch);
    document.querySelectorAll('.results').forEach(area => {
        const controls = document.querySelector('.column-scroll');
        if (!controls) return;
        tableNavigation(area, area.querySelector('#result_list'), controls);
    });
    document.querySelectorAll('.change-form .submit-row').forEach(groupSaves);
    document.querySelectorAll('.section-picker').forEach(sectionPicker);
    document.querySelectorAll('#toggle-filters').forEach(submissionFilters);
    document.querySelectorAll('#changelist-form').forEach(selectionControls);
    document.querySelectorAll('#contest-order').forEach(contestOrder);
    disclosures();
    protectForms();
    labelFields(document);
    window.addEventListener('load', enhanceWidgets);
}());
