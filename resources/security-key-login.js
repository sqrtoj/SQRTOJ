(function () {
    'use strict';

    const messages = document.currentScript.dataset;
    const form = document.getElementById('2fa-form');
    const button = document.getElementById('use-webauthn');
    const cancel = document.getElementById('cancel-webauthn');
    const feedback = document.getElementById('webauthn-feedback');
    const response = form.elements.webauthn_response;
    let pending;

    function report(message, failed = false) {
        feedback.setAttribute('role', 'status');
        feedback.classList.toggle('field-error', failed);
        feedback.textContent = message;
    }

    function stop(message = '', failed = false) {
        pending?.abort();
        pending = null;
        response.value = '';
        button.hidden = false;
        if (document.activeElement === cancel) button.focus();
        cancel.hidden = true;
        report(message, failed);
    }

    function encodeResponse(credential) {
        const data = credential.response;
        return JSON.stringify({
            id: credential.id,
            response: {
                authData: urlSafeBase64Encode(data.authenticatorData),
                clientData: urlSafeBase64Encode(data.clientDataJSON),
                signature: Array.from(new Uint8Array(data.signature), byte => byte.toString(16).padStart(2, '0')).join('')
            }
        });
    }

    button.addEventListener('click', async function () {
        if (pending || form.hasAttribute('data-posting')) return;
        if (!navigator.onLine) return report(messages.offline, true);
        if (!window.PublicKeyCredential || !navigator.credentials?.get) return report(messages.unsupported, true);
        pending = new AbortController();
        const {signal} = pending;
        const timer = setTimeout(() => stop(messages.contact, true), 12000);
        signal.addEventListener('abort', () => clearTimeout(timer), {once: true});
        cancel.hidden = false;
        cancel.focus();
        button.hidden = true;
        report(messages.loading);
        let failure = messages.contact;
        try {
            const result = await fetch(messages.url, {
                signal, cache: 'no-store', mode: 'same-origin', redirect: 'error'
            });
            if (!result.ok) throw new Error();
            const publicKey = decodeJSONBytes(await result.json());
            if (signal.aborted) return;
            clearTimeout(timer);
            // The platform prompt has its own timeout and can be cancelled independently.
            failure = messages.failed;
            report(messages.verify);
            const credential = await navigator.credentials.get({publicKey, signal});
            if (signal.aborted) return;
            if (!navigator.onLine) return stop(messages.offline, true);
            response.value = encodeResponse(credential);
            form.requestSubmit();
            stop();
        } catch (error) {
            if (signal.aborted) return;
            const cancelled = error.name === 'NotAllowedError' || error.name === 'AbortError';
            stop(cancelled ? messages.cancelled : failure, !cancelled);
        }
    });

    cancel.addEventListener('click', () => stop(messages.cancelled));
    form.addEventListener('keydown', event => {
        if (pending && event.key === 'Escape') {
            event.preventDefault();
            stop(messages.cancelled);
        }
    });
    form.elements.totp_or_scratch_code?.addEventListener('input', () => stop());
    form.addEventListener('submit', () => {
        if (!response.value) stop(navigator.onLine ? '' : messages.offline, !navigator.onLine);
    });
    window.addEventListener('offline', () => stop(messages.offline, true));
    window.addEventListener('online', () => {
        if (feedback.textContent === messages.offline) report('');
    });
    window.addEventListener('pagehide', () => stop());
    window.addEventListener('pageshow', event => { if (event.persisted) stop(); });
    document.getElementById('reload-webauthn').hidden = true;
    button.hidden = false;
    if (feedback.getAttribute('role') === 'alert') button.focus();
}());
