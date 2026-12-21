(function () {
    'use strict';

    // Enhance the existing Django widgets. Keep their offsets, formats and callbacks.
    const labels = document.currentScript.dataset;
    const locale = document.documentElement.lang || undefined;
    const caption = new Intl.DateTimeFormat(locale, {month: 'long', year: 'numeric'});
    const fullDate = new Intl.DateTimeFormat(locale, {dateStyle: 'full'});
    const weekday = new Intl.DateTimeFormat(locale, {weekday: 'long'});
    const shortWeekday = new Intl.DateTimeFormat(locale, {weekday: locale?.startsWith('vi') ? 'narrow' : 'short'});
    const arrows = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7};
    let active;

    function position() {
        if (!active) return;
        const {box, toggle} = active;
        const viewport = window.visualViewport;
        const gap = 8;
        const left = (viewport?.offsetLeft || 0) + gap;
        const top = (viewport?.offsetTop || 0) + gap;
        const width = (viewport?.width || document.documentElement.clientWidth) - 2 * gap;
        const height = (viewport?.height || window.innerHeight) - 2 * gap;
        box.style.maxWidth = width + 'px';
        box.style.maxHeight = height + 'px';
        const anchor = toggle.getBoundingClientRect();
        const rect = box.getBoundingClientRect();
        const right = left + width - rect.width;
        const bottom = top + height - rect.height;
        const beside = anchor.right + gap <= right;
        const x = beside ? anchor.right + gap : Math.max(anchor.right - rect.width, left + (width - rect.width) / 2);
        let y = beside ? anchor.top : anchor.bottom + gap;
        if (!beside && y > bottom && anchor.top - gap - rect.height >= top) y = anchor.top - gap - rect.height;
        box.style.left = Math.max(left, Math.min(x, right)) + 'px';
        box.style.top = Math.max(top, Math.min(y, bottom)) + 'px';
    }

    function dismiss(restoreFocus) {
        if (!active) return;
        const {toggle, close} = active;
        active = null;
        close();
        toggle.setAttribute('aria-expanded', 'false');
        if (restoreFocus) toggle.focus();
    }

    function leave(event) {
        if (active && !active.box.contains(event.target) && !active.toggle.contains(event.target)) dismiss(false);
    }

    function focusDay(days, index) {
        const day = days[index];
        days.forEach(link => { link.tabIndex = link === day ? 0 : -1; });
        day.focus();
    }

    function prepareMonth(box, calendar) {
        const {currentYear, currentMonth} = calendar;
        const first = new Date(currentYear, currentMonth - 1, 1);
        const today = window.DateTimeShortcuts.now();
        const sameMonth = today.getFullYear() === currentYear && today.getMonth() + 1 === currentMonth;
        box.querySelector('caption').textContent = caption.format(first);
        const offset = (first.getDay() + 7 - window.CalendarNamespace.firstDayOfWeek) % 7;
        box.querySelectorAll('th').forEach((cell, index) => {
            const date = new Date(currentYear, currentMonth - 1, 1 - offset + index);
            // Keep seven distinct column headings even at twice the normal text size.
            cell.scope = 'col';
            cell.setAttribute('aria-label', weekday.format(date));
            cell.textContent = shortWeekday.format(date).slice(0, 2);
        });
        const days = Array.from(box.querySelectorAll('td a'));
        const selected = days.findIndex(link => link.parentNode.classList.contains('selected'));
        const current = sameMonth ? today.getDate() - 1 : -1;
        const start = selected >= 0 ? selected : Math.max(0, current);
        days.forEach((link, index) => {
            link.setAttribute('role', 'button');
            link.setAttribute('aria-label', fullDate.format(new Date(currentYear, currentMonth - 1, index + 1)));
            link.setAttribute('aria-pressed', String(index === selected));
            link.parentNode.classList.toggle('today', index === current);
            if (index === current) link.setAttribute('aria-current', 'date');
            link.tabIndex = index === start ? 0 : -1;
        });
        return days;
    }

    function moveDay(event, box, calendar) {
        const key = event.key;
        const day = Number(event.target.textContent);
        const paging = key === 'PageUp' || key === 'PageDown';
        let days = Array.from(box.querySelectorAll('td a'));
        let next = day + (arrows[key] || 0);
        if (key === 'Home') next = Math.max(1, day - event.target.parentNode.cellIndex);
        else if (key === 'End') next = Math.min(days.length, day + 6 - event.target.parentNode.cellIndex);
        else if (!arrows[key] && !paging) return;
        event.preventDefault();
        if (paging || next < 1 || next > days.length) {
            const previous = key === 'PageUp' || next < 1;
            if (previous) calendar.drawPreviousMonth();
            else calendar.drawNextMonth();
            const oldLength = days.length;
            days = prepareMonth(box, calendar);
            if (paging) next = Math.min(day, days.length);
            else next += previous ? days.length : -oldLength;
            position();
        }
        focusDay(days, next - 1);
    }

    // Django sets input.value silently. Signal changes, including undo, to the draft guard.
    function watchChoice(container, input) {
        let before;
        container.addEventListener('click', () => { before = input.value; }, true);
        container.addEventListener('click', () => {
            if (input.value !== before) input.dispatchEvent(new Event('change', {bubbles: true}));
        });
        container.addEventListener('keydown', event => {
            if (event.key !== ' ' || !event.target.matches('a')) return;
            event.preventDefault();
            event.target.click();
        });
    }

    function enhance(toggle) {
        const shortcuts = window.DateTimeShortcuts;
        const index = Number(toggle.id.match(/\d+$/)[0]);
        const date = toggle.id.startsWith('calendar');
        const input = (date ? shortcuts.calendarInputs : shortcuts.clockInputs)[index];
        const calendar = date && shortcuts.calendars[index];
        const box = document.getElementById(toggle.id.replace('link', 'box'));
        const close = date ? shortcuts.dismissCalendarFunc[index] : shortcuts.dismissClockFunc[index];
        const name = toggle.firstElementChild.title;
        toggle.setAttribute('aria-label', name);
        toggle.setAttribute('aria-haspopup', 'dialog');
        toggle.setAttribute('aria-controls', box.id);
        toggle.setAttribute('aria-expanded', 'false');
        box.setAttribute('role', 'dialog');
        box.setAttribute('aria-label', name);
        box.style.position = 'fixed';
        for (const container of [toggle.parentNode, box]) {
            container.querySelectorAll('a').forEach(link => link.setAttribute('role', 'button'));
            watchChoice(container, input);
        }

        if (calendar) {
            box.querySelector('.calendarnav-previous').setAttribute('aria-label', labels.previous);
            box.querySelector('.calendarnav-next').setAttribute('aria-label', labels.next);
            const status = document.createElement('span');
            status.className = 'staff-sr-only';
            status.setAttribute('role', 'status');
            box.appendChild(status);
            // Django only redraws when it can parse a date. Don't leave a stale
            // selection behind when staff clear the field or type an invalid date.
            toggle.addEventListener('click', () => { calendar.selected = undefined; }, true);
        }
        toggle.addEventListener('click', () => {
            if (active?.toggle === toggle) return dismiss(true);
            dismiss(false);
            active = {toggle, box, close};
            toggle.setAttribute('aria-expanded', 'true');
            if (calendar) {
                if (!calendar.selected) {
                    const today = shortcuts.now();
                    calendar.drawDate(today.getMonth() + 1, today.getFullYear());
                }
                prepareMonth(box, calendar);
            }
            position();
            box.scrollTop = 0;
            box.querySelector(calendar ? 'td a[tabindex="0"]' : 'a').focus();
        });
        box.addEventListener('click', event => {
            const link = event.target.closest('a');
            if (!link) return;
            if (link.matches('.calendarnav-previous, .calendarnav-next')) {
                prepareMonth(box, calendar);
                box.querySelector('[role=status]').textContent = box.querySelector('caption').textContent;
                position();
            } else {
                dismiss(!!link.closest('.calendar-cancel'));
            }
        });
        box.addEventListener('keydown', event => {
            if (event.isComposing || event.defaultPrevented) return;
            if (event.key === 'Escape') {
                event.preventDefault();
                dismiss(true);
            } else if (event.key === 'Tab') {
                // Django appends the box at the end of body. Resume from its trigger.
                if (event.shiftKey && event.target === box.querySelector('a')) {
                    event.preventDefault();
                    dismiss(true);
                } else if (!event.shiftKey && event.target.closest('.calendar-cancel')) dismiss(true);
            } else if (calendar && event.target.closest('td')) moveDay(event, box, calendar);
        });
    }

    function init() {
        document.querySelectorAll('.datetimeshortcuts a[id]:not([aria-controls])').forEach(enhance);
    }

    window.addEventListener('load', () => {
        if (!window.DateTimeShortcuts) return;
        init();
        // Adding an inline rebuilds the shortcuts for the whole form.
        window.django?.jQuery(document).on('formset:added', init);
        document.addEventListener('click', leave, true);
        document.addEventListener('focusin', leave);
        window.addEventListener('resize', position);
        window.addEventListener('scroll', position, {passive: true});
        window.visualViewport?.addEventListener('resize', position);
    });
}());
