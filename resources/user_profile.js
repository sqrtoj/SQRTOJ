function initSubmissionActivity(activity, metadata) {
    'use strict';

    const section = document.getElementById('submission-activity');
    const heading = document.getElementById('submission-activity-header');
    const lookup = document.getElementById('activity-lookup');
    const period = document.getElementById('activity-period');
    const grid = document.getElementById('submission-activity-table');
    const months = section.querySelector('.activity-months');
    const output = document.getElementById('activity-day');
    const scroller = section.querySelector('.submission-activity-scroll');
    const steps = section.querySelectorAll('.activity-inspector button');
    const language = document.documentElement.lang;
    // The server has already applied the viewer's zone. Work in calendar days
    // so browser timezone settings and daylight saving cannot move a cell.
    const dayFormat = new Intl.DateTimeFormat(language, {
        day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'
    });
    const monthFormat = new Intl.DateTimeFormat(language, {month: 'short', timeZone: 'UTC'});
    const [currentYear, month, day] = metadata.today;
    const today = Date.UTC(currentYear, month - 1, day);
    const dayLength = 86400000;
    let cells = [];
    let selected;

    function selectDay(cell) {
        if (!cell) return;
        if (selected) {
            selected.tabIndex = -1;
            selected.removeAttribute('aria-current');
        }
        selected = cell;
        selected.tabIndex = 0;
        selected.setAttribute('aria-current', 'date');
        output.textContent = cell.getAttribute('aria-label');
        if (cell.href) output.href = cell.href;
        else output.removeAttribute('href');
        steps.forEach(button => {
            const index = Number(cell.dataset.day) + Number(button.dataset.step);
            button.setAttribute('aria-disabled', String(!cells[index]));
        });
    }

    function rememberDay() {
        const activityDay = {period: period.value, date: selected?.dataset.date};
        history.replaceState({...history.state, activityDay}, '');
    }

    function revealDay() {
        if (!selected || !scroller.clientWidth) return;
        const bounds = selected.getBoundingClientRect();
        const viewport = scroller.getBoundingClientRect();
        const left = viewport.left + grid.rows[0].cells[0].offsetWidth + 12;
        if (bounds.left < left) scroller.scrollLeft -= left - bounds.left;
        else if (bounds.right > viewport.right - 8) scroller.scrollLeft += bounds.right - viewport.right + 8;
    }

    function render(savedDate) {
        const recent = period.value === 'recent';
        const year = recent ? currentYear : Number(period.value);
        const priorDay = Math.min(day, new Date(Date.UTC(year - 1, month, 0)).getUTCDate());
        const start = recent ? Date.UTC(year - 1, month - 1, priorDay + 1) : Date.UTC(year, 0, 1);
        const end = recent ? today : Date.UTC(year, 11, 31);
        const days = [];
        let total = 0;
        let peak = 0;
        let latest;
        for (let time = start; time <= Math.min(end, today); time += dayLength) {
            const date = new Date(time);
            const key = date.toISOString().slice(0, 10);
            const count = activity[key] || 0;
            if (count) latest = days.length;
            total += count;
            peak = Math.max(peak, count);
            days.push({date, key, count});
        }
        heading.textContent = ngettext('%(cnt)d submission', '%(cnt)d submissions', total).replace('%(cnt)d', total);
        section.hidden = !total;
        grid.querySelectorAll('td').forEach(cell => cell.remove());
        months.replaceChildren();
        cells = [];
        selected = null;
        if (!total) return;

        const offset = new Date(start).getUTCDay();
        const weeks = Math.ceil(((end - start) / dayLength + 1 + offset) / 7);
        const rows = Array.from(grid.rows, () => document.createDocumentFragment());
        section.style.setProperty('--weeks', weeks);
        for (let index = 0; index < weeks * 7; index++) {
            const cell = document.createElement('td');
            rows[index % 7].append(cell);
            const entry = days[index - offset];
            if (!entry) {
                cell.setAttribute('aria-hidden', 'true');
                continue;
            }
            const {date, key, count} = entry;
            const week = Math.floor(index / 7);
            if (date.getUTCDate() === 1 && weeks - week >= 3) {
                const label = document.createElement('span');
                label.textContent = language === 'vi' ? 'T' + (date.getUTCMonth() + 1) : monthFormat.format(date);
                label.style.gridColumn = String(week + 2);
                months.append(label);
            }
            const description = ngettext('%(cnt)d submission on %(date)s', '%(cnt)d submissions on %(date)s', count)
                .replace('%(cnt)d', count).replace('%(date)s', dayFormat.format(date));
            cell.className = 'activity-' + Math.ceil(count * 4 / peak);
            const target = count ? cell.appendChild(document.createElement('a')) : cell;
            if (count) target.href = lookup.action + '?date=' + key;
            target.classList.add('activity-label');
            target.title = description;
            target.setAttribute('aria-label', description);
            target.dataset.day = cells.length;
            target.dataset.date = key;
            target.tabIndex = -1;
            cells.push(target);
        }
        rows.forEach((row, index) => grid.rows[index].append(row));
        selectDay(cells.find(cell => cell.dataset.date === savedDate) || cells[latest]);
        scroller.scrollLeft = scroller.scrollWidth;
        revealDay();
    }

    if (window.ResizeObserver) new ResizeObserver(revealDay).observe(scroller);
    else window.addEventListener('resize', revealDay);
    steps.forEach(button => button.addEventListener('click', function () {
        selectDay(cells[Number(selected.dataset.day) + Number(button.dataset.step)]);
        revealDay();
    }));
    grid.addEventListener('focusin', function (event) {
        if (!event.target.hasAttribute('data-day')) return;
        selectDay(event.target);
        revealDay();
    });
    grid.addEventListener('click', function (event) {
        if (!event.target.hasAttribute('data-day')) return;
        selectDay(event.target);
        if (event.target.href) rememberDay();
    });
    output.addEventListener('click', rememberDay);
    grid.addEventListener('keydown', function (event) {
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.isComposing) return;
        const index = Number(event.target.dataset.day);
        const target = {ArrowLeft: index - 7, ArrowRight: index + 7, ArrowUp: index - 1,
            ArrowDown: index + 1, Home: 0, End: cells.length - 1}[event.key];
        if (target === undefined) return;
        event.preventDefault();
        cells[target]?.focus();
    });
    period.addEventListener('change', () => render());
    const saved = history.state?.activityDay;
    period.value = saved?.period || 'recent';
    if (!period.value) period.value = 'recent';
    period.hidden = !Object.keys(activity).length;
    render(saved?.date);
    lookup.hidden = true;
}

// The linked table is also the chart's data source and no-script alternative.
(function () {
    'use strict';

    const chart = document.getElementById('rating-chart');
    if (!chart) return;
    const inspector = document.querySelector('.rating-inspector');
    const [previous, next] = inspector.querySelectorAll('button');
    const detail = inspector.querySelector('a');
    const results = Array.from(document.querySelectorAll('.rating-results tbody tr')).reverse();
    const scores = results.map(row => Number(row.dataset.rating));
    const min = Math.min(...scores);
    const max = Math.max(...scores);
    const first = Number(results[0].dataset.time);
    const last = Number(results[results.length - 1].dataset.time);
    let selected = results.length - 1;
    let width = 0;
    let points;

    function svgNode(tag, attributes) {
        const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
        for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
        return node;
    }

    function describe(index) {
        const row = results[index];
        if (!row) return;
        points[selected].removeAttribute('data-current');
        selected = index;
        points[index].setAttribute('data-current', '');
        const link = row.querySelector('a');
        const change = row.cells[3].textContent.trim();
        detail.href = link.href;
        detail.querySelector('strong').textContent = link.textContent;
        detail.querySelector('span').textContent = row.dataset.date + ' · #' + row.cells[1].textContent +
            ' · ' + scores[index] + (index ? ' (' + change + ')' : '');
        previous.setAttribute('aria-disabled', String(!index));
        next.setAttribute('aria-disabled', String(index === results.length - 1));
    }

    function draw() {
        if (!chart.clientWidth || chart.clientWidth === width) return;
        width = chart.clientWidth;
        const plot = svgNode('svg', {viewBox: '0 0 ' + width + ' 192'});
        const coords = results.map((row, index) => {
            const fraction = last !== first ? (row.dataset.time - first) / (last - first) :
                results.length === 1 ? 0.5 : index / (results.length - 1);
            return [44 + (width - 60) * fraction, min === max ? 88 : 16 + (max - scores[index]) * 132 / (max - min)];
        });
        const ticks = min === max ? [0.5] : max - min === 1 ? [0, 1] : [0, 0.5, 1];
        ticks.forEach(fraction => {
            const y = min === max ? 88 : 16 + fraction * 132;
            const label = svgNode('text', {x: 0, y: y + 5});
            label.textContent = Math.round(max - (max - min) * fraction);
            plot.append(label, svgNode('line', {x1: 44, x2: width, y1: y, y2: y}));
        });
        [results[0], results[results.length - 1]].forEach((row, index) => {
            if (index && row.dataset.date === results[0].dataset.date) return;
            const label = svgNode('text', {x: index ? width : 44, y: 182, 'text-anchor': index ? 'end' : 'start'});
            label.textContent = row.dataset.date;
            plot.append(label);
        });
        plot.append(svgNode('polyline', {points: coords.join(' ')}));
        points = results.map((row, index) => {
            const link = svgNode('a', {href: row.querySelector('a').href, tabindex: -1});
            const [cx, cy] = coords[index];
            link.append(svgNode('circle', {cx, cy, r: 4}), svgNode('circle', {cx, cy, r: 12, opacity: 0}));
            link.addEventListener('mouseenter', () => describe(index));
            plot.append(link);
            return link;
        });
        chart.replaceChildren(plot);
        describe(selected);
        previous.hidden = next.hidden = results.length === 1;
        inspector.hidden = false;
    }

    previous.addEventListener('click', () => describe(selected - 1));
    next.addEventListener('click', () => describe(selected + 1));
    draw();
    if (window.ResizeObserver) new ResizeObserver(draw).observe(chart);
    else window.addEventListener('resize', draw);
})();
