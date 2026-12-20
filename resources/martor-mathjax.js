// Page content, live messages and Martor previews share one MathJax startup.
// URLs come from the template, never from user-authored preview HTML.
(function (script) {
    'use strict';

    if (script?.dataset.mathLibrary) {
        if (!window.sqrtojTypeset) install();
        var content = document.getElementById('content');
        // Long discussions can contain math even when the problem does not.
        // Keep the initial request independent of comments below the fold.
        if (content && window.IntersectionObserver) {
            var comments = content.querySelectorAll('.comment-content');
            if (comments.length) {
                var observer = new IntersectionObserver(function (entries) {
                    entries.forEach(function (entry) {
                        if (!entry.isIntersecting) return;
                        observer.unobserve(entry.target);
                        window.sqrtojTypeset(entry.target);
                    });
                });
                comments.forEach(function (comment) { observer.observe(comment); });
            }
        }
        window.sqrtojTypeset(content, script.dataset);
    } else if (!window.sqrtojTypeset) {
        install();
    }

    function install() {
        var $ = window.jQuery || window.django?.jQuery;
        var ready;
        var sources;
        var queue = Promise.resolve();
        var formulas = /~[^~]+~|\$\$|\\(?:\(|\[|begin\{|(?:eq)?ref\{)/;

        function needsMath(region) {
            var deferComments = region.id === 'content' && window.IntersectionObserver;
            if (Array.from(region.querySelectorAll('.tex-text, .mathjax, .math')).some(function (formula) {
                return !deferComments || !formula.closest('.comment-content');
            })) return true;
            var walker = document.createTreeWalker(region, NodeFilter.SHOW_TEXT);
            var node;
            while ((node = walker.nextNode())) {
                if (!formulas.test(node.data)) continue;
                if (deferComments && node.parentElement.closest('.comment-content')) continue;
                if (!node.parentElement.closest(
                    'script, style, textarea, code, pre, mjx-container, .ace_editor, .post-preview[hidden]'
                )) return true;
            }
            return false;
        }

        function load(url) {
            return new Promise(function (resolve, reject) {
                var tag = document.createElement('script');
                tag.onload = resolve;
                tag.onerror = reject;
                tag.src = url;
                document.head.appendChild(tag);
            });
        }

        function start() {
            if (ready) return ready;
            if (window.MathJax?.startup?.promise) return window.MathJax.startup.promise;
            ready = load(sources.mathConfig).then(function () {
                window.MathJax.startup = {typeset: false};
                return load(sources.mathLibrary);
            }).then(function () {
                return window.MathJax.startup.promise;
            }).catch(function (error) {
                ready = null;
                throw error;
            });
            return ready;
        }

        window.sqrtojTypeset = function (region, urls) {
            if (urls?.mathLibrary) sources = urls;
            if (!region || !sources || !needsMath(region)) return;
            queue = queue.then(start).then(function () {
                if (!region.isConnected) return;
                return window.MathJax.typesetPromise([region]).then(function () {
                    region.querySelectorAll('.tex-image').forEach(function (img) { img.hidden = true; });
                    region.querySelectorAll('.tex-text').forEach(function (span) { span.style.display = ''; });
                });
            }).catch(function () {
                // Preserve the original image or TeX. The next preview may retry.
                return false;
            });
            return queue;
        };

        if ($) $(document).on('martor:preview', function (event, $content) {
            if (!$content.find('.require-mathjax-support').length) return;
            window.sqrtojTypeset($content[0], $content.closest('.main-martor')[0]?.dataset);
        });
    }
})(document.currentScript);
