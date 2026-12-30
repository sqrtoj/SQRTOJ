// Patterns are evaluated only in this worker. The form can cancel a slow expression.
self.onmessage = function (event) {
    const {text, query, sensitive, word, limit} = event.data;
    const needle = word ? '(?<![\\p{ID_Continue}$])(?:' + query + ')(?![\\p{ID_Continue}$])' : query;
    try {
        const pattern = new RegExp(needle, sensitive ? 'gmu' : 'gimu');
        const ranges = [];
        const groups = [];
        // Ace retains the file's line endings. Search the same logical lines as
        // a textarea so ^ and $ never match inside a Windows line break.
        const newline = text.match(/\r\n?/)?.[0];
        const content = newline ? text.replaceAll(newline, '\n') : text;
        let nextBreak = newline === '\r\n' ? content.indexOf('\n') : -1;
        let extra = 0;
        // Matches arrive in order. Map both ends back in one forward pass.
        function sourceOffset(index) {
            while (nextBreak >= 0 && nextBreak < index) {
                extra++;
                nextBreak = content.indexOf('\n', nextBreak + 1);
            }
            return index + extra;
        }

        let captures = 0;
        for (const match of content.matchAll(pattern)) {
            if (ranges.length >= limit) return self.postMessage({error: 'limit'});
            ranges.push([sourceOffset(match.index), sourceOffset(match.index + match[0].length)]);
            if (match.length > 1) {
                const values = match.slice(1);
                for (let i = 0; i < values.length; i++) {
                    if (newline && values[i]) values[i] = values[i].replaceAll('\n', newline);
                    captures += 1 + (values[i]?.length || 0);
                    if (captures > 1048576) return self.postMessage({error: 'limit'});
                }
                groups.push(values);
            }
        }
        self.postMessage({ranges, groups});
    } catch (error) {
        self.postMessage({error: 'invalid'});
    }
};
