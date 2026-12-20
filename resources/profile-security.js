(function () {
    'use strict';

    const messages = document.currentScript.dataset;
    const token = document.querySelector('#edit-form [name=csrfmiddlewaretoken]').value;
    const generate = document.getElementById('generate-scratch-codes-button');
    const codesPanel = document.getElementById('scratch-codes-regen');
    const codes = document.getElementById('scratch-codes');
    const codesFeedback = document.getElementById('scratch-feedback');
    const keys = document.getElementById('key-form');

    function report(target, key, failed = false) {
        target.hidden = !key;
        target.textContent = key ? messages[key] : '';
        target.classList.toggle('field-error', failed);
    }

    async function requestJSON(url, fields, controller = new AbortController()) {
        const timeout = setTimeout(() => controller.abort(), 20000);
        try {
            const response = await fetch(url, {
                method: fields ? 'POST' : 'GET',
                headers: {'X-CSRFToken': token, 'Accept': 'application/json'},
                mode: 'same-origin',
                cache: 'no-store',
                redirect: 'error',
                body: fields ? new URLSearchParams(fields) : undefined,
                signal: controller.signal,
            });
            if (!response.ok) throw new Error();
            return await response.json();
        } finally {
            clearTimeout(timeout);
        }
    }

    function clearCodes() {
        codesPanel.hidden = true;
        codes.textContent = '';
        report(codesFeedback);
    }

    function bindCodes(trigger, setKeysBusy) {
        let revision = 0;
        trigger.hidden = false;
        document.getElementById('dismiss-codes').addEventListener('click', () => {
            clearCodes();
            trigger.focus();
        });
        window.addEventListener('pagehide', () => {
            if (trigger.disabled) setKeysBusy(false);
            revision++;
            clearCodes();
            trigger.disabled = false;
        });
        trigger.addEventListener('click', async () => {
            if (!navigator.onLine) return report(codesFeedback, 'offline', true);
            if (!window.confirm(trigger.dataset.confirm)) return;
            const current = ++revision;
            trigger.disabled = true;
            setKeysBusy(true);
            clearCodes();
            report(codesFeedback, 'generate');
            try {
                const payload = await requestJSON(trigger.dataset.url, {});
                if (current !== revision) return;
                const values = payload.data.codes;
                if (!Array.isArray(values) || !values.length || !values.every(code => typeof code === 'string')) {
                    throw new Error();
                }
                codes.textContent = values.join('\n');
                document.getElementById('hidden-word')?.remove();
                codesPanel.hidden = false;
                trigger.textContent = messages.regenerate;
                report(codesFeedback, 'generated');
            } catch (failure) {
                if (current === revision) report(codesFeedback, 'unknown', true);
            } finally {
                if (current === revision) {
                    trigger.disabled = false;
                    setKeysBusy(false);
                }
            }
        });
    }

    function bindKeys(form) {
        const list = document.getElementById('key-list');
        const feedback = document.getElementById('key-feedback');
        const name = document.getElementById('new-webauthn-name');
        const add = document.getElementById('new-webauthn');
        const cancel = document.getElementById('key-cancel');
        const refresh = document.getElementById('key-refresh');
        let pending;

        function setBusy(busy) {
            for (const button of list.querySelectorAll('.webauthn-delete')) {
                button.hidden = false;
                button.disabled = busy;
            }
            add.disabled = name.disabled = busy;
            form.setAttribute('aria-busy', String(busy));
        }

        function finish(key, data) {
            if (typeof data.keys !== 'string' || typeof data.webauthn !== 'boolean' ||
                    typeof data.totp !== 'boolean') throw new Error();
            // Use the server's current permissions without replacing the draft or visible recovery codes.
            list.innerHTML = data.keys;
            const tools = document.getElementById('scratch-tools');
            tools.hidden = !data.webauthn && !data.totp;
            if (tools.hidden) clearCodes();
            const required = document.getElementById('totp-required');
            if (required) {
                required.hidden = data.webauthn;
                document.getElementById('totp-disable').hidden = !data.webauthn;
            }
            report(feedback, key);
            refresh.hidden = true;
            setBusy(false);
            name.focus({preventScroll: true});
        }

        name.addEventListener('input', () => {
            if (name.hasAttribute('aria-invalid')) {
                name.removeAttribute('aria-invalid');
                name.removeAttribute('aria-describedby');
                report(feedback);
            }
        });
        name.addEventListener('invalid', () => {
            name.setAttribute('aria-invalid', 'true');
            name.setAttribute('aria-describedby', feedback.id);
            report(feedback, 'invalid', true);
        });
        form.addEventListener('submit', async event => {
            event.preventDefault();
            if (add.disabled || generate.disabled) return;
            name.value = name.value.trim();
            if (!name.reportValidity()) return;
            if (!navigator.onLine) return report(feedback, 'offline', true);
            if (!window.PublicKeyCredential || !navigator.credentials?.create) {
                return report(feedback, 'unsupported', true);
            }
            pending = new AbortController();
            const {signal} = pending;
            setBusy(true);
            generate.disabled = true;
            cancel.hidden = false;
            cancel.focus();
            report(feedback, 'register');
            let error = 'contact';
            try {
                const publicKey = decodeJSONBytes(await requestJSON(form.dataset.url, null, pending));
                error = 'failed';
                const credential = await navigator.credentials.create({publicKey, signal});
                if (signal.aborted) throw new Error();
                cancel.hidden = true;
                error = 'unconfirmed';
                const data = await requestJSON(form.dataset.url, {
                    name: name.value,
                    credential: JSON.stringify({
                        id: credential.id,
                        response: {
                            attObj: urlSafeBase64Encode(credential.response.attestationObject),
                            clientData: urlSafeBase64Encode(credential.response.clientDataJSON),
                        },
                    }),
                });
                finish('added', data);
                name.value = '';
            } catch (failure) {
                const cancelled = error !== 'unconfirmed' &&
                    (signal.aborted || ['NotAllowedError', 'AbortError'].includes(failure.name));
                if (failure.name === 'InvalidStateError') error = 'exists';
                setBusy(false);
                refresh.hidden = error !== 'unconfirmed' && error !== 'contact';
                report(feedback, cancelled ? 'cancelled' : error, !cancelled);
                add.focus();
            } finally {
                pending = null;
                cancel.hidden = true;
                generate.disabled = false;
            }
        });
        cancel.addEventListener('click', () => pending?.abort());
        window.addEventListener('pagehide', () => pending?.abort());
        form.hidden = false;

        setBusy(false);
        list.addEventListener('click', async event => {
            const button = event.target.closest('.webauthn-delete');
            if (!button || button.disabled || generate.disabled) return;
            if (!navigator.onLine) return report(feedback, 'offline', true);
            if (!window.confirm(messages.delete)) return;
            setBusy(true);
            generate.disabled = true;
            report(feedback, 'deleting');
            try {
                finish('deleted', await requestJSON(button.dataset.deleteUrl, {}));
            } catch (failure) {
                setBusy(false);
                report(feedback, 'deleteFailed', true);
                refresh.hidden = false;
                button.focus();
            } finally {
                generate.disabled = false;
            }
        });
        return setBusy;
    }

    if (generate) bindCodes(generate, keys ? bindKeys(keys) : () => {});
}());
