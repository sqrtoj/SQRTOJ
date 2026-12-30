(function () {
    'use strict';

    function connectChecklistPopup(group, list) {
        const add = group.parentElement.querySelector(':scope > .add-related');
        const jquery = window.django?.jQuery;
        if (!add || !jquery || !list.id) return;

        // Django 3.2 adds new options to a select with the popup's name.
        // Keep the native checkboxes as the only successful form controls.
        const receiver = document.createElement('select');
        receiver.hidden = true;
        receiver.id = list.id;
        list.id += '_choices';
        group.append(receiver);
        const actions = group.querySelector('.checklist-actions');
        if (list.querySelector('input:enabled')) actions.append(add);
        jquery(receiver).on('change', () => {
            const option = receiver.selectedOptions[0];
            if (!option) return;
            let input = Array.from(list.querySelectorAll('input')).find(item => item.value === option.value);
            if (!input) {
                const label = document.createElement('label');
                input = document.createElement('input');
                input.type = 'checkbox';
                input.name = group.dataset.field;
                input.value = option.value;
                label.append(input, option.text);
                list.appendChild(document.createElement('li')).append(label);
                group.querySelector('p.help')?.remove();
                if (!actions.contains(add)) actions.append(add);
            }
            receiver.replaceChildren();
            input.checked = true;
            input.dispatchEvent(new Event('change', {bubbles: true}));
            input.focus();
        });
    }

    function checklist(group) {
        const list = group.querySelector('ul');
        const actions = group.querySelector('.checklist-actions');
        const toggle = actions.querySelector('[data-select-all]');
        const counter = actions.querySelector('output');
        const choices = () => Array.from(list.querySelectorAll('input[type=checkbox]:enabled'));
        function sync() {
            const available = choices();
            const count = available.filter(input => input.checked).length;
            actions.hidden = !available.length;
            toggle.checked = count > 0 && count === available.length;
            toggle.indeterminate = count > 0 && count < available.length;
            counter.value = count + ' / ' + available.length;
        }
        toggle.addEventListener('change', () => {
            const changed = choices().filter(input => input.checked !== toggle.checked);
            changed.forEach(input => { input.checked = toggle.checked; });
            // Update the group and draft once for the whole change.
            changed[0]?.dispatchEvent(new Event('change', {bubbles: true}));
        });
        list.addEventListener('change', sync);
        group.form?.addEventListener('reset', () => queueMicrotask(sync));
        window.addEventListener('pageshow', sync);
        connectChecklistPopup(group, list);
        sync();
    }

    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('.checklist').forEach(checklist);
    });
}());
