// Index consecutive edits in the worker. Jumping to a later change must not
// require painting every intervening row or counting a partial page as a file.
function compareSources(sources) {
    // jsdiff splits on LF. Keep a distinct marker for a bare CR so its line
    // numbers match the reader even in a file with mixed line endings.
    const [before, after] = sources.map(source => source.replace(/\r(?!\n)/g, '\r\r\n'));
    const {hunks} = self.Diff.structuredPatch('', '', before, after, '', '', {context: 3});
    const blocks = [];
    const changes = [];
    let size = 0;
    let added = 0;
    let removed = 0;
    for (const hunk of hunks) {
        let oldLine = hunk.oldStart;
        let newLine = hunk.newStart;
        if (hunks.length > 1 || oldLine > 1 || newLine > 1) {
            const range = '@@ -' + oldLine + ',' + hunk.oldLines + ' +' + newLine + ',' + hunk.newLines + ' @@';
            blocks.push({start: size++, range});
        }
        let block;
        for (const line of hunk.lines) {
            const sign = line[0];
            if (sign === '\\') continue;
            const changed = sign !== ' ';
            if (!block || changed !== block.changed) {
                if (changed) changes.push(size);
                block = {start: size, oldLine, newLine, changed, before: [], after: []};
                blocks.push(block);
            }
            const text = line.slice(1).replace(/\r\r$/, '␍').replace(/\r$/, '␍␊');
            if (sign !== '+') {
                block.before.push(text);
                oldLine++;
            }
            if (sign !== '-') newLine++;
            if (sign === '-') removed++;
            if (sign === '+') {
                added++;
                block.after.push(text);
            }
            size = block.start + Math.max(block.before.length, block.after.length);
        }
    }

    // Patch metadata for a completely deleted file can refer to the empty
    // side. Derive the end marker independently from each original instead.
    const ends = [before, after].map(text => text && !text.endsWith('\n') ? text.split('\n').length : 0);
    return {blocks, changes, size, added, removed, ends};
}

self.onmessage = function (event) {
    const {library, sources} = event.data;
    importScripts(library);
    self.postMessage(compareSources(sources));
};
