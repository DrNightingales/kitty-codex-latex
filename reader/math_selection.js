// Runs in Qt's isolated application world. Page scripts stay disabled.
function showReaderImage(index, source) {
    const slot = document.querySelector(`span[data-reader-image="${index}"]`);
    if (!slot) return;
    const image = new Image();
    image.className = 'reader-image';
    image.alt = slot.textContent;
    image.onload = () => slot.replaceWith(image);
    image.src = source;
}

function selectAt(x, y, extend) {
    const range = document.caretRangeFromPoint(x, y);
    if (!range) return;
    const selection = getSelection();
    if (extend && selection.anchorNode) {
        selection.extend(range.startContainer, range.startOffset);
    } else {
        selection.collapse(range.startContainer, range.startOffset);
    }
}

function startSelection() {
    const selection = getSelection();
    if (!selection.isCollapsed) return;
    // Start on the first visible line even after scrolling into a paragraph.
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    while (walker.nextNode()) {
        const node = walker.currentNode;
        if (!node.data.trim() || node.parentElement.closest('annotation')) continue;
        range.selectNodeContents(node);
        for (const rect of range.getClientRects()) {
            if (rect.top < 0 || rect.bottom > innerHeight || rect.right <= 0 ||
                rect.left >= innerWidth || !rect.width) continue;
            selectAt(Math.max(rect.left, 0) + 1, rect.top + rect.height / 2, false);
            selection.modify('extend', 'forward', 'character');
            if (!selection.isCollapsed) return;
        }
    }
}

function moveSelection(direction, unit) {
    const selection = getSelection();
    selection.modify('extend', direction, unit);
    if (!selection.focusNode) return;
    const caret = document.createRange();
    caret.setStart(selection.focusNode, selection.focusOffset);
    caret.collapse(true);
    const r = caret.getBoundingClientRect();
    if (r.bottom > innerHeight || r.top < 0) scrollBy(0, r.top - innerHeight / 2);
    if (r.right > innerWidth || r.left < 0) scrollBy(r.left - innerWidth / 2, 0);
}

// Pandoc already wraps highlighted source lines in spans. Give plain blocks
// the same structure, preserving the newline text nodes for manual selection.
const listings = new WeakMap();
for (const code of document.querySelectorAll('pre > code')) {
    const pre = code.parentElement;
    if (!code.children.length) {
        const lines = code.textContent.split('\n');
        code.replaceChildren();
        lines.forEach((text, index) => {
            if (index) code.append('\n');
            const line = document.createElement('span');
            line.textContent = text;
            code.append(line);
        });
    }
    const panel = document.createElement('div');
    panel.className = 'reader-listing';
    panel.dataset.language = [...pre.classList].find(name =>
        !['sourceCode', 'numberSource', 'numberLines'].includes(name)) || 'code';
    const button = document.createElement('button');
    button.setAttribute('aria-label', 'Copy');
    listings.set(button, code);
    pre.before(panel);
    panel.append(button, pre);
    code.style.setProperty('--digits', String(code.children.length).length);
}

function formulaText(math) {
    if (math.matches('img.reader-score')) return math.alt;
    return math.querySelector('annotation[encoding="application/x-tex"]')?.textContent.trim()
        || math.querySelector('semantics > :first-child')?.textContent || math.textContent;
}

// A soft wrap never splits a source line. Keep MathML and the line spans
// supplied by Pandoc intact, including spans for empty code lines.
let lineSelection;
function readerLines() {
    const lines = [];
    let prose;
    function append(node, text) {
        if (!prose) {
            if (!text.trim()) return;
            prose = {first: node, text: ''};
            lines.push(prose);
        }
        prose.last = node;
        prose.text += text;
    }
    function visit(node) {
        if (node.nodeType === Node.TEXT_NODE) return append(node, node.data);
        if (node.nodeType !== Node.ELEMENT_NODE || node.matches('button, .reader-help')) return;
        if (node.matches('pre > code')) {
            prose = null;
            for (const line of node.children) {
                lines.push({first: line, last: line, text: line.textContent});
            }
            return;
        }
        if (node.matches(jumpSelectors.formula)) {
            prose = null;
            lines.push({first: node, last: node, text: formulaText(node)});
            return;
        }
        if (node.matches('math')) return append(node, '$' + formulaText(node) + '$');
        const boundary = node.matches('p,div,br,h1,h2,h3,h4,h5,h6,li,blockquote,pre,td,th,figcaption');
        if (boundary) prose = null;
        node.childNodes.forEach(visit);
        if (boundary) prose = null;
    }
    visit(document.body);
    return lines;
}

function lineRange(first, last = first) {
    const range = document.createRange();
    range.setStartBefore(first.first);
    range.setEndAfter(last.last);
    return range;
}

function startLines() {
    const lines = readerLines();
    if (!lines.length) return;
    const selection = getSelection();
    const focus = selection.focusNode;
    let index = currentJump ? lines.findIndex(line => currentJump.contains(line.first)) : -1;
    if (index < 0 && focus) {
        index = lines.findIndex(line => line.first.contains(focus) ||
            lineRange(line).isPointInRange(focus, selection.focusOffset));
    }
    if (index < 0) index = lines.findIndex(line => lineRange(line).getBoundingClientRect().bottom > 0);
    if (index < 0) index = lines.length - 1;
    selection.removeAllRanges();
    clearCopy();
    clearJump();
    lineSelection = {lines, anchor: index, focus: index};
    moveLines(0);
}

function moveLines(delta) {
    if (!lineSelection) return;
    const {lines, anchor, focus} = lineSelection;
    const next = Math.max(0, Math.min(lines.length - 1, focus + delta));
    lineSelection.focus = next;
    // Text highlights alone leave gaps in fractions and skip blank code lines.
    const start = Math.min(anchor, next);
    const end = Math.max(anchor, next);
    for (let i = Math.min(focus, next); i <= Math.max(focus, next); i++) {
        const node = lines[i].first;
        if (node.matches?.('math, img.reader-score, pre > code > span')) {
            node.classList.toggle('reader-line', i >= start && i <= end);
        }
    }
    const range = lineRange(lines[start], lines[end]);
    CSS.highlights.set('reader-lines', new Highlight(range));
    const rect = lineRange(lines[next]).getBoundingClientRect();
    if (rect.top < 0 || rect.height > innerHeight) scrollBy(0, rect.top);
    else if (rect.bottom > innerHeight) scrollBy(0, rect.bottom - innerHeight);
}

function cancelSelection() {
    document.querySelectorAll('.reader-line').forEach(node => node.classList.remove('reader-line'));
    CSS.highlights.delete('reader-lines');
    lineSelection = null;
    getSelection().removeAllRanges();
}

function copyLines() {
    const {lines, anchor, focus} = lineSelection;
    const selected = lines.slice(Math.min(anchor, focus), Math.max(anchor, focus) + 1);
    const highlight = CSS.highlights.get('reader-lines');
    document.querySelectorAll('.reader-line').forEach(node => node.classList.add('reader-copied'));
    cancelSelection();
    CSS.highlights.set('reader-copy', highlight);
    return selected.map(line => line.text).join('\n') || '\n';
}

// A partial MathML selection can omit operators or flatten superscripts.
function selectedFormula(selection) {
    if (selection.isCollapsed || !selection.rangeCount) return null;
    const node = selection.getRangeAt(0).commonAncestorContainer;
    const element = node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
    return element?.closest('math');
}

function sectionTarget(fragment) {
    const literal = document.getElementById(fragment);
    if (literal || !fragment.includes('%')) return literal;
    try {
        return document.getElementById(decodeURIComponent(fragment));
    } catch (error) {
        if (!(error instanceof URIError)) throw error;
        return null;
    }
}

let pressedButton;
let pressedLink;
function handlePointer(x, y, phase) {
    const hit = document.elementFromPoint(x, y);
    const link = hit?.closest('a[href]');
    if (phase === 'press') {
        clearJump();
        if (lineSelection) cancelSelection();
        pressedButton = listings.has(hit) ? hit : null;
        pressedLink = link;
    } else if (phase === 'drag') {
        pressedLink = null;
    }
    if (pressedButton) {
        if (phase !== 'release') return;
        const button = pressedButton;
        pressedButton = null;
        if (button !== hit) return;
        return copyListing(button);
    }
    selectAt(x, y, phase !== 'press');
    if (phase === 'release') {
        const selection = getSelection();
        const clicked = link && link === pressedLink && selection.isCollapsed;
        pressedLink = null;
        if (clicked) {
            const href = link.getAttribute('href');
            if (!href.startsWith('#')) return {href};
            sectionTarget(href.slice(1))?.scrollIntoView();
            return;
        }
        const math = selectedFormula(selection);
        return math ? formulaText(math) : selection.toString();
    }
}

function copyListing(button) {
    button.setAttribute('aria-label', 'Copied');
    clearTimeout(button.resetLabel);
    button.resetLabel = setTimeout(() => button.setAttribute('aria-label', 'Copy'), 1400);
    return listings.get(button).textContent;
}

// Paint a copy confirmation without changing the selection or text layout.
function clearCopy() {
    document.querySelectorAll('.reader-copied').forEach(node => node.classList.remove('reader-copied'));
    CSS.highlights.delete('reader-copy');
}

function copySelection(useJump) {
    const selection = getSelection();
    clearCopy();
    if (lineSelection) return copyLines();
    const math = selectedFormula(selection);
    if (math) {
        selection.removeAllRanges();
        math.classList.add('reader-copied');
        return formulaText(math);
    }
    const text = selection.toString();
    if (text) {
        CSS.highlights.set('reader-copy', new Highlight(selection.getRangeAt(0).cloneRange()));
    }
    selection.removeAllRanges();
    if (text || !useJump || !currentJump) return text;
    if (currentJump.matches(jumpSelectors.code)) {
        return copyListing(currentJump.querySelector('button'));
    }
    currentJump.classList.add('reader-copied');
    if (currentJump.matches(jumpSelectors.formula)) {
        return formulaText(currentJump);
    }
    return currentJump.innerText;
}

// Keep the reply mounted so closing help preserves scroll and selection.
const shortcuts = document.createElement('aside');
shortcuts.className = 'reader-help';
shortcuts.innerHTML = [
    '<header><strong>Reader shortcuts</strong><span>? · Esc · q to return</span></header>',
    '<div class="reader-keys">',
    '<section><h3>Navigate</h3><dl>',
    '<dt>j / k · ↓ / ↑</dt><dd>Scroll down / up</dd>',
    '<dt>h / l · ← / →</dt><dd>Pan left / right</dd>',
    '<dt>Space / b</dt><dd>Page down / up</dd>',
    '<dt>Ctrl+D / Ctrl+U</dt><dd>Half page ↓ / ↑</dd>',
    '<dt>gg / G</dt><dd>Top / bottom</dd>',
    '<dt>Wheel</dt><dd>Scroll</dd>',
    '<dt>Click link</dt><dd>Open in browser or jump to section</dd></dl></section>',
    '<section><h3>Jump next / previous</h3><dl>',
    '<dt>n / p</dt><dd>Heading</dd>',
    '<dt>f / F</dt><dd>Formula or score</dd>',
    '<dt>x / X</dt><dd>Code block</dd>',
    '<dt>Tab / Shift+Tab</dt><dd>All three</dd>',
    '<dt>Enter</dt><dd>Copy jump target</dd></dl></section>',
    '<section><h3>Reader</h3><dl>',
    '<dt>[ / ]</dt><dd>Previous / next reply</dd>',
    '<dt>+ / −</dt><dd>Zoom in / out</dd>',
    '<dt>0</dt><dd>Reset zoom</dd>',
    '<dt>c</dt><dd>Read clipboard</dd>',
    '<dt>?</dt><dd>Toggle shortcuts</dd>',
    '<dt>q / Esc</dt><dd>Close reader</dd></dl></section>',
    '<section><h3>Select and copy</h3><dl>',
    '<dt>Drag</dt><dd>Copy on release</dd>',
    '<dt>Copy</dt><dd>Copy a code block</dd>',
    '<dt>v</dt><dd>Select characters</dd>',
    '<dt>Shift+V</dt><dd>Select lines or whole formulas</dd>',
    '<dt>j / k</dt><dd>Extend down / up</dd>',
    '<dt>g / G</dt><dd>Extend to start / end</dd>',
    '<dt>h / l</dt><dd>Previous / next character</dd>',
    '<dt>w / b</dt><dd>Next / previous word</dd>',
    '<dt>0 / $</dt><dd>Line start / end</dd>',
    '<dt>y / Enter</dt><dd>Copy selection</dd>',
    '<dt>Esc</dt><dd>Cancel selection</dd></dl></section>',
    '</div>'
].join('');

function showHelp(open) {
    if (open) {
        document.body.append(shortcuts);
        shortcuts.scrollTop = 0;
    } else {
        shortcuts.remove();
    }
}

function scrollReader(x, y, absolute = false) {
    if (!shortcuts.isConnected) clearJump();
    const target = shortcuts.isConnected ? shortcuts : document.scrollingElement;
    if (absolute) target.scrollTo(0, y ? target.scrollHeight : 0);
    else target.scrollBy(x, y);
}

// Keep an explicit target because several items near the end of a reply
// can share the same scroll position, even when the whole reply fits.
const jumpSelectors = {
    heading: 'h1,h2,h3,h4,h5,h6',
    formula: 'math[display="block"], img.reader-score',
    code: '.reader-listing'
};
jumpSelectors.all = Object.values(jumpSelectors).join(',');
let currentJump, highlightTimer;

function clearJump() {
    clearTimeout(highlightTimer);
    currentJump?.classList.remove('reader-target');
    currentJump = null;
}

function jumpTo(kind, step) {
    if (shortcuts.isConnected) return;
    const items = [...document.querySelectorAll(jumpSelectors[kind])];
    if (!items.length) return;
    if (step < 0) items.reverse();
    const next = items.find(item => {
        if (currentJump) {
            const order = step > 0 ? Node.DOCUMENT_POSITION_FOLLOWING : Node.DOCUMENT_POSITION_PRECEDING;
            return currentJump.compareDocumentPosition(item) & order;
        }
        return step > 0 ? item.getBoundingClientRect().top >= -1 :
            item.getBoundingClientRect().top < -1;
    }) || items[0];
    clearJump();
    getSelection().removeAllRanges();
    currentJump = next;
    next.classList.add('reader-target');
    next.scrollIntoView({block: 'start', inline: 'nearest'});
    highlightTimer = setTimeout(() => next.classList.remove('reader-target'), 1000);
}
