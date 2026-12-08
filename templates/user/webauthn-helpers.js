function urlSafeBase64Decode(text) {
    return Uint8Array.from([...atob(text.replace(/_/g, '/').replace(/-/g, '+'))], x => x.charCodeAt(0));
}

function urlSafeBase64Encode(buffer) {
    return btoa(String.fromCharCode(...new Uint8Array(buffer)))
        .replace(/\//g, '_')
        .replace(/\+/g, '-')
        .replace(/=+/g, '');
}

function decodeJSONBytes(object) {
    if (object === null || typeof object !== 'object') {
        return object;
    }
    for (const key in object) {
        if (Object.prototype.hasOwnProperty.call(object, key)) {
            const value = object[key];
            if (value === null || typeof value !== 'object') {
                continue;
            }
            if (Array.isArray(value)) {
                value.forEach((element, index, array) => {
                    if (element === null || typeof element !== 'object') {
                        return;
                    }
                    if (element._bytes) {
                        array[index] = urlSafeBase64Decode(element._bytes);
                    } else {
                        decodeJSONBytes(element);
                    }
                });
            } else if (value._bytes) {
                object[key] = urlSafeBase64Decode(value._bytes);
            } else {
                decodeJSONBytes(value);
            }
        }
    }
    return object;
}
