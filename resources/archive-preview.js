// A local preview is optional. Large archives still go through the server's upload validation.
const previewArchive = (function (src) {
    'use strict';
    let loading;
    function loadLibrary() {
        if (window.JSZip) return Promise.resolve(window.JSZip);
        if (loading) return loading;
        loading = new Promise(resolve => {
            const script = document.createElement('script');
            script.src = src;
            script.onload = () => resolve(window.JSZip);
            script.onerror = () => {
                loading = null;
                script.remove();
                resolve(null);
            };
            document.head.appendChild(script);
        });
        return loading;
    }

    return async function (file) {
        // JSZip retains the whole file in memory.
        if (file.size > 64 * 1024 * 1024) return null;
        const library = await loadLibrary();
        return library ? library.loadAsync(file) : null;
    };
}(document.currentScript.dataset.library));
