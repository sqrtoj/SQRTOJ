document.querySelectorAll('.auth-password button').forEach(function (button) {
    var input = document.getElementById(button.getAttribute('aria-controls'));
    if (!input || input.type !== 'password') return;
    function reveal(visible) {
        input.type = visible ? 'text' : 'password';
        button.setAttribute('aria-pressed', String(visible));
    }
    function mask() { reveal(false); }
    button.hidden = false;
    button.addEventListener('click', function () { reveal(input.type === 'password'); });
    input.form.addEventListener('submit', mask);
    input.form.addEventListener('reset', mask);
    window.addEventListener('pagehide', mask);
    document.addEventListener('visibilitychange', function () { if (document.hidden) mask(); });
});
