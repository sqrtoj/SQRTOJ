(function (scriptEl) {
    var $jq = window.jQuery || (window.django && window.django.jQuery);
    if (!$jq) return;

    var scriptBase = '';
    if (scriptEl && scriptEl.src) {
        scriptBase = scriptEl.src.replace(/martor-mathjax\.js(?:\?.*)?$/, '');
    }

    var loadingState = 'idle';
    var pendingQueue = [];

    function typesetContent($content) {
        if (!window.MathJax || !$content || !$content.length) return;
        var ready = (window.MathJax.startup && window.MathJax.startup.promise)
            ? window.MathJax.startup.promise
            : Promise.resolve();
        ready.then(function () {
            if (typeof window.MathJax.typesetPromise === 'function') {
                return window.MathJax.typesetPromise([$content[0]]);
            }
        }).then(function () {
            $content.find('.tex-image').hide();
            $content.find('.tex-text').show();
        });
    }

    function flushQueue() {
        var items = pendingQueue.splice(0, pendingQueue.length);
        for (var i = 0; i < items.length; i++) {
            typesetContent(items[i]);
        }
    }

    function inferStaticBase(configUrl) {
        if (configUrl) {
            var stripped = configUrl.replace(/mathjax_config\.js(?:\?.*)?$/, '');
            if (stripped !== configUrl) return stripped;
        }
        if (scriptBase) return scriptBase;
        if (window.STATIC_URL) return window.STATIC_URL;
        return '/static/';
    }

    $jq(function ($) {
        $(document).on('martor:preview', function (e, $content) {
            var $jax = $content.find('.require-mathjax-support');
            if (!$jax.length) return;

            if (
                window.MathJax &&
                ((window.MathJax.startup && window.MathJax.startup.promise) ||
                    typeof window.MathJax.typesetPromise === 'function')
            ) {
                loadingState = 'loaded';
                typesetContent($content);
                return;
            }

            pendingQueue.push($content);
            if (loadingState === 'loading') {
                return;
            }

            loadingState = 'loading';
            var configUrl = $jax.attr('data-config');
            var staticBase = inferStaticBase(configUrl);
            if (staticBase.charAt(staticBase.length - 1) !== '/') {
                staticBase += '/';
            }
            if (!configUrl) {
                configUrl = staticBase + 'mathjax_config.js';
            }
            window.__SQRTOJ_MATHJAX_STATIC_BASE = staticBase;

            $.ajax({
                type: 'GET',
                url: configUrl,
                dataType: 'script',
                cache: true,
                success: function () {
                    window.MathJax = window.MathJax || {};
                    window.MathJax.startup = $.extend({}, window.MathJax.startup, {typeset: false});
                    $.ajax({
                        type: 'GET',
                        url: staticBase + 'mathjax/tex-chtml.js',
                        dataType: 'script',
                        cache: true,
                        success: function () {
                            loadingState = 'loaded';
                            flushQueue();
                        },
                        error: function () {
                            loadingState = 'idle';
                            pendingQueue.length = 0;
                        }
                    });
                },
                error: function () {
                    loadingState = 'idle';
                    pendingQueue.length = 0;
                }
            });
        });
    });
})(document.currentScript);
