(function () {
    'use strict';

    const checkbox = document.getElementById('id_submission_download');
    const problem = document.getElementById('id_submission_problem_glob');
    if (problem) problem.required = true;
    if (checkbox && checkbox.type === 'checkbox') {
        const options = document.getElementById('submission-options');
        const comments = document.getElementById('id_comment_download');
        const empty = document.getElementById('export-empty');
        checkbox.setAttribute('aria-controls', options.id);
        function update() {
            options.hidden = options.disabled = !checkbox.checked;
            const valid = comments.checked || checkbox.checked;
            comments.setCustomValidity(valid ? '' : empty.textContent);
            if (valid) {
                empty.hidden = true;
                comments.removeAttribute('aria-invalid');
                comments.removeAttribute('aria-describedby');
            }
        }
        comments.addEventListener('invalid', () => {
            empty.hidden = false;
            comments.setAttribute('aria-invalid', 'true');
            comments.setAttribute('aria-describedby', empty.id);
        });
        comments.addEventListener('change', update);
        checkbox.addEventListener('change', update);
        window.addEventListener('pageshow', update);
        update();
    }
    $('.task-form .time-remaining').each(function () { count_down($(this)); });
}());
