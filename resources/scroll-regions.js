// A wide code sample or data table should have a tab stop only when it can scroll.
var registerScrollRegions = (function () {
    function update(element) {
        if (element.scrollWidth > element.clientWidth + 1) element.tabIndex = 0;
        else element.removeAttribute('tabindex');
    }
    var observer = window.ResizeObserver && new ResizeObserver(function (entries) {
        entries.forEach(function (entry) { update(entry.target); });
    });

    return function (root) {
        root.querySelectorAll('.content-description pre, .content-description .table-responsive, [data-scrollable]').forEach(function (element) {
            if (observer) observer.observe(element);
            update(element);
        });
    };
})();

document.addEventListener('DOMContentLoaded', function () { registerScrollRegions(document); });

// Keep the start of a wrapped line visible even when the line is taller than the screen.
function revealCodeLine(line, toolbar) {
    const bounds = line.getBoundingClientRect();
    const inset = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
    // The tools can start below the fold. Only their pinned height covers code after scrolling.
    const style = getComputedStyle(toolbar);
    const pinned = style.position === 'sticky' && !toolbar.hidden
        ? (parseFloat(style.top) || 0) + toolbar.getBoundingClientRect().height : 0;
    const top = Math.max(inset, pinned);
    if (bounds.top >= top && bounds.bottom <= innerHeight) return;
    const room = innerHeight - top - bounds.height;
    window.scrollBy(0, bounds.top - top - Math.max(0, room / 2));
}
