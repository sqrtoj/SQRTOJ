(function () {
    var staticBase = window.__SQRTOJ_MATHJAX_STATIC_BASE || '/static/';
    if (document.currentScript && document.currentScript.src) {
        // ManifestStaticFilesStorage inserts a content hash before the extension.
        staticBase = new URL('.', document.currentScript.src).href;
    } else if (!window.__SQRTOJ_MATHJAX_STATIC_BASE && window.STATIC_URL) {
        staticBase = window.STATIC_URL;
    }
    if (staticBase.charAt(staticBase.length - 1) !== '/') {
        staticBase += '/';
    }
    var mathjaxBase = staticBase + 'mathjax';

    window.MathJax = {
        tex: {
            inlineMath: [
                ['~', '~'],
                ['\\(', '\\)']
            ]
        },
        options: {
            enableMenu: false,
            enableSpeech: false,
            enableBraille: false
        },
        chtml: {
            fontURL: mathjaxBase + '/mathjax-newcm/woff2',
            dynamicPrefix: mathjaxBase + '/mathjax-newcm/dynamic'
        },
        loader: {
            paths: {
                'mathjax-newcm': mathjaxBase + '/mathjax-newcm',
                sre: mathjaxBase + '/sre',
                mathmaps: mathjaxBase + '/sre/mathmaps'
            },
            pathFilters: [
                function (data) {
                    if (data.name.indexOf('[mathjax-newcm]/chtml/dynamic/') === 0) {
                        data.name = data.name.replace('[mathjax-newcm]/chtml/dynamic/', '[mathjax-newcm]/dynamic/');
                    }
                    return true;
                }
            ]
        },
        output: {
            font: 'mathjax-newcm'
        }
    };
})();

