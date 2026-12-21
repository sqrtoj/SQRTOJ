(function () {
    'use strict';

    function searchKey(text) {
        return text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').trim();
    }

    function setup(picker) {
        const select = picker.querySelector('select[multiple]');
        if (!select || select.disabled) return;
        const choices = picker.querySelector('.organization-choices');
        const search = choices.querySelector('input[type=search]');
        const list = choices.querySelector('ul');
        const empty = choices.querySelector('p');
        const status = choices.querySelector('.organization-position');
        const template = choices.querySelector('template');
        const confirmLeave = picker.closest('[data-leave-confirm]')?.dataset.leaveConfirm;
        const more = choices.querySelector('.show-more');
        const clear = choices.querySelector('.clear-search');
        const batch = 40;
        const rows = new WeakMap();
        const keys = new WeakMap();
        const labels = Array.from(select.labels);
        const memberships = Array.from(select.querySelectorAll('option[selected]'));
        let limit = batch;
        let dragging;

        function render() {
            const term = searchKey(search.value);
            const selected = select.selectedOptions;
            // Keep the last visible checkbox mounted when a long membership list shrinks.
            if (!term) limit = Math.max(limit, selected.length);
            const focus = document.activeElement;
            let count = 0;
            let hasMore = false;
            // Keep all options in the form, but only build checkboxes for the visible batch.
            for (const option of select.options) {
                if (term) {
                    if (!keys.has(option)) keys.set(option, searchKey(option.text));
                    if (!keys.get(option).includes(term)) continue;
                }
                if (count === limit) {
                    hasMore = true;
                    break;
                }
                const row = rows.get(option) || createRow(option);
                if (list.children[count] !== row) list.insertBefore(row, list.children[count] || null);
                row.draggable = !term && selected.length > 1 && option.selected && !option.disabled;
                row.querySelector('input').checked = option.selected;
                for (const button of row.querySelectorAll('button')) {
                    button.hidden = !row.draggable;
                    if (!button.hidden) {
                        const next = count + Number(button.dataset.step);
                        button.setAttribute('aria-disabled', String(next < 0 || next >= selected.length));
                    }
                }
                count++;
            }
            while (list.children.length > count) list.lastElementChild.remove();
            more.hidden = !hasMore;
            empty.hidden = count !== 0;
            clear.hidden = !term;
            search.hidden = select.options.length < 8 && !term;
            for (const label of labels) {
                if (search.hidden) label.removeAttribute('for');
                else label.htmlFor = search.id;
            }
            if (list.contains(focus)) {
                focus.focus({preventScroll: true});
                focus.scrollIntoView({block: 'nearest'});
            }
        }

        function filter() {
            limit = batch;
            list.scrollTop = 0;
            render();
        }

        function notify() {
            select.dispatchEvent(new Event('change', {bubbles: true}));
        }

        function move(option, neighbor, focus) {
            if (!neighbor || neighbor === option) return;
            const after = neighbor.index > option.index;
            const row = rows.get(option);
            select.insertBefore(option, after ? neighbor.nextSibling : neighbor);
            notify();
            focus.focus({preventScroll: true});
            row.scrollIntoView({block: 'nearest'});
            const selected = Array.from(select.selectedOptions);
            status.textContent = option.text + ' · ' + picker.dataset.position + ' ' +
                (selected.indexOf(option) + 1) + ' / ' + selected.length;
        }

        function createRow(option) {
            const row = template.content.firstElementChild.cloneNode(true);
            const checkbox = row.querySelector('input');
            row.querySelector('span').textContent = option.text;
            checkbox.disabled = option.disabled;
            checkbox.autocomplete = 'off';
            checkbox.addEventListener('change', () => {
                if (!checkbox.checked && option.defaultSelected && confirmLeave &&
                        !window.confirm(option.text + '\n' + confirmLeave)) {
                    checkbox.checked = true;
                    return;
                }
                option.selected = checkbox.checked;
                notify();
            });
            for (const button of row.querySelectorAll('button')) {
                const action = button.getAttribute('aria-label');
                button.title = action;
                button.setAttribute('aria-label', action + ' · ' + option.text);
                button.addEventListener('click', () => {
                    const selected = Array.from(select.selectedOptions);
                    move(option, selected[selected.indexOf(option) + Number(button.dataset.step)], button);
                });
            }
            row.addEventListener('dragstart', event => {
                dragging = option;
                event.dataTransfer.effectAllowed = 'move';
                event.dataTransfer.setData('text/plain', '');
            });
            row.addEventListener('dragend', () => { dragging = null; });
            row.addEventListener('dragover', event => {
                if (dragging && row.draggable) event.preventDefault();
            });
            row.addEventListener('drop', event => {
                if (!dragging || !row.draggable) return;
                event.preventDefault();
                move(dragging, option, rows.get(dragging).querySelector('input'));
                dragging = null;
            });
            rows.set(option, row);
            return row;
        }

        function sync() {
            // This also handles a related object added by Django's popup.
            Array.from(select.selectedOptions).forEach((option, index) => {
                if (option.index !== index) select.insertBefore(option, select.options[index]);
            });
            render();
        }

        function resetSearch() {
            search.value = '';
            filter();
            search.focus();
        }

        more.addEventListener('click', () => {
            const start = list.children.length;
            limit = start + batch;
            render();
            list.children[start]?.querySelector('input')?.focus();
        });
        clear.addEventListener('click', resetSearch);
        choices.addEventListener('keydown', event => {
            if (event.key !== 'Escape' || !search.value || event.isComposing || event.keyCode === 229) return;
            event.preventDefault();
            event.stopPropagation();
            resetSearch();
        });
        search.addEventListener('input', event => {
            if (!event.isComposing) filter();
        });
        search.addEventListener('compositionend', filter);
        search.addEventListener('keydown', event => {
            if (event.isComposing || event.keyCode === 229) return;
            if (event.key === 'Enter' || event.key === 'ArrowDown') {
                event.preventDefault();
                list.querySelector('li:not([hidden]) input:enabled')?.focus();
            }
        });
        if (window.django?.jQuery) window.django.jQuery(select).on('change', sync);
        else select.addEventListener('change', sync);
        // Reset runs before the browser restores the fields. Native reset does not
        // undo reordering, and Django adds popup options with defaultSelected.
        select.form?.addEventListener('reset', event => {
            window.setTimeout(() => {
                if (event.defaultPrevented) return;
                for (const option of Array.from(select.selectedOptions)) {
                    if (!memberships.includes(option)) option.selected = false;
                }
                select.prepend(...memberships);
                limit = batch;
                list.scrollTop = 0;
                status.textContent = '';
                notify();
            }, 0);
        });
        window.addEventListener('pageshow', event => {
            if (event.persisted) sync();
        });
        if (select.id) {
            search.id = select.id + '-search';
            list.id = select.id + '-options';
            search.setAttribute('aria-controls', list.id);
        }
        for (const name of ['aria-invalid', 'aria-describedby']) {
            if (select.hasAttribute(name)) search.setAttribute(name, select.getAttribute(name));
        }
        sync();
        select.hidden = true;
        choices.hidden = false;
    }

    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('.organization-picker').forEach(setup);
    });
})();
