// Select2 4.0 generates a new search box and remove controls outside the original label.
function labelSelectFields(form) {
    var $ = window.jQuery || window.django?.jQuery;
    if (!$) return;
    form.querySelectorAll('select.select2-hidden-accessible').forEach(function (field) {
        var label = field.labels[0];
        var instance = $(field).data('select2');
        if (!instance || (!label && !field.hasAttribute('aria-label'))) return;
        var selection = instance.$selection[0];
        var search = selection.querySelector('input');
        if (label && !label.id) label.id = field.id + '-label';

        function nameControl(control) {
            if (!control) return;
            if (control.matches('input[type=search]')) control.removeAttribute('role');
            if (label) {
                var value = control === selection && !field.multiple && control.querySelector('.select2-selection__rendered');
                control.setAttribute('aria-labelledby', label.id + (value?.id ? ' ' + value.id : ''));
            } else {
                control.removeAttribute('aria-labelledby');
                control.setAttribute('aria-label', field.getAttribute('aria-label'));
            }
        }

        // A Django inline can be renumbered or moved without recreating its widget.
        [selection, search].forEach(function (control) {
            if (!control) return;
            nameControl(control);
            ['aria-invalid', 'aria-describedby'].forEach(function (name) {
                if (field.hasAttribute(name)) control.setAttribute(name, field.getAttribute(name));
            });
        });
        if (selection.hasAttribute('data-labelled')) return;
        selection.setAttribute('data-labelled', '');

        function updateChoices() {
            selection.querySelectorAll('span.select2-selection__choice__remove').forEach(function (icon) {
                var button = document.createElement('button');
                button.type = 'button';
                button.className = icon.className;
                button.textContent = icon.textContent;
                var remove = field.form?.dataset.remove || document.body.dataset.remove;
                button.setAttribute('aria-label', remove + ' ' + icon.parentNode.title);
                button.addEventListener('keydown', function (event) {
                    if (event.key === ' ' || event.key === 'Enter') event.stopPropagation();
                });
                button.addEventListener('click', function () {
                    requestAnimationFrame(function () { selection.querySelector('input').focus(); });
                });
                icon.replaceWith(button);
            });
        }

        label?.addEventListener('click', function (event) {
            if (!field.isConnected || field.disabled) return;
            event.preventDefault();
            (search || selection).focus();
        });
        selection.setAttribute('aria-haspopup', instance.$results.attr('role') || 'listbox');
        $(field).on('select2:open', function () {
            nameControl(instance.$dropdown.find('input')[0]);
            selection.setAttribute('aria-controls', instance.$results[0].id);
            nameControl(instance.$results[0]);
            // Select2 appends this popup to the body, outside the form's main landmark.
            instance.$dropdown.attr('role', 'region');
            nameControl(instance.$dropdown[0]);
        }).on('select2:close', function () {
            selection.removeAttribute('aria-controls');
        });
        if (field.multiple) {
            instance.on('selection:update', updateChoices);
            updateChoices();
        }
    });
}
