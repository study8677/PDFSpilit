// Offline tests for the interval-split output preview in
// pdfSplit/templates/split_options.html.
//
// The tests execute the template's real inline script against a tiny fake DOM,
// so no browser, Flask server, PDF file or upload is required.
//
// Run with: node --test tests/test_split_options_preview.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const templatePath = path.join(here, '..', 'pdfSplit', 'templates', 'split_options.html');
const templateHtml = fs.readFileSync(templatePath, 'utf8');

function extractInlineScript(html) {
    const match = html.match(/<script>([\s\S]*?)<\/script>/);
    assert.ok(match, 'inline script not found in split_options.html');
    return match[1];
}

class FakeClassList {
    constructor(initial) {
        this._names = new Set((initial || '').split(/\s+/).filter(Boolean));
    }
    add(name) { this._names.add(name); }
    remove(name) { this._names.delete(name); }
    contains(name) { return this._names.has(name); }
}

class FakeElement {
    constructor(id, { value = '', dataset = {}, classes = '' } = {}) {
        this.id = id;
        this.value = value;
        this.dataset = dataset;
        this.style = {};
        this.classList = new FakeClassList(classes);
        this.required = false;
        this.hidden = false;
        this.textContent = '';
        this._listeners = new Map();
    }

    addEventListener(type, handler) {
        if (!this._listeners.has(type)) {
            this._listeners.set(type, []);
        }
        this._listeners.get(type).push(handler);
    }

    dispatch(type) {
        const event = {
            type,
            defaultPrevented: false,
            preventDefault() { this.defaultPrevented = true; },
        };
        for (const handler of this._listeners.get(type) || []) {
            handler.call(this, event);
        }
        return event;
    }
}

// Renders the template script for a fictional page count and wires it to a
// minimal fake DOM that mirrors the elements in split_options.html.
function renderSplitOptions(pages) {
    const jinjaNumPages = /\{\{\s*num_pages\s*\|\s*tojson\s*\}\}/g;
    const script = extractInlineScript(templateHtml).replace(jinjaNumPages, String(pages));
    assert.ok(!script.includes('{{'), 'unexpected Jinja expression left in inline script');

    const elements = new Map();
    const add = (element) => {
        elements.set(element.id, element);
        return element;
    };

    const splitTypeInput = add(new FakeElement('split_type', { value: 'single' }));
    add(new FakeElement('customOptions'));
    add(new FakeElement('intervalOptions'));
    add(new FakeElement('page_ranges'));
    const intervalInput = add(new FakeElement('interval', { value: '1' }));
    const intervalPreview = add(new FakeElement('intervalPreview'));
    intervalPreview.hidden = true; // matches the hidden attribute in the template
    const form = add(new FakeElement('splitForm'));

    const cards = ['single', 'custom', 'interval'].map((type) =>
        new FakeElement('', {
            dataset: { type },
            classes: type === 'single' ? 'option-card selected' : 'option-card',
        })
    );

    const documentListeners = new Map();
    const document = {
        getElementById: (id) => elements.get(id) || null,
        querySelectorAll: (selector) => (selector === '.option-card' ? cards : []),
        addEventListener: (type, handler) => {
            if (!documentListeners.has(type)) {
                documentListeners.set(type, []);
            }
            documentListeners.get(type).push(handler);
        },
    };

    const alerts = [];
    const context = vm.createContext({
        document,
        alert: (message) => alerts.push(message),
    });

    vm.runInContext(script, context, { filename: 'split_options.html' });
    for (const handler of documentListeners.get('DOMContentLoaded') || []) {
        handler();
    }

    return {
        alerts,
        selectMode(type) {
            const card = cards.find((c) => c.dataset.type === type);
            assert.ok(card, `unknown mode: ${type}`);
            card.dispatch('click');
            assert.equal(splitTypeInput.value, type);
        },
        setInterval(value) {
            intervalInput.value = value;
            intervalInput.dispatch('input');
        },
        submit() {
            return form.dispatch('submit');
        },
        previewVisible() {
            return !intervalPreview.hidden && intervalPreview.textContent !== '';
        },
        previewText() {
            return intervalPreview.textContent;
        },
    };
}

test('preview element is hidden by default and announced as a polite status', () => {
    const tag = templateHtml.match(/<div[^>]*id="intervalPreview"[^>]*>/);
    assert.ok(tag, 'intervalPreview element is missing from split_options.html');
    assert.match(tag[0], /\bhidden\b/);
    assert.match(tag[0], /aria-live="polite"/);
});

test('five-page document with interval 2 previews 3 PDFs and a 1-page final PDF', () => {
    const page = renderSplitOptions(5);
    page.selectMode('interval');
    page.setInterval('2');
    assert.equal(page.previewVisible(), true);
    assert.equal(page.previewText(), '将生成 3 个PDF文件（最后一个文件：1 页）');
});

test('five-page document with interval 5 previews one 5-page PDF', () => {
    const page = renderSplitOptions(5);
    page.selectMode('interval');
    page.setInterval('5');
    assert.equal(page.previewVisible(), true);
    assert.equal(page.previewText(), '将生成 1 个PDF文件（最后一个文件：5 页）');
});

test('exact divisibility: six pages with interval 2 previews 3 PDFs and a 2-page final PDF', () => {
    const page = renderSplitOptions(6);
    page.selectMode('interval');
    page.setInterval('2');
    assert.equal(page.previewText(), '将生成 3 个PDF文件（最后一个文件：2 页）');
});

test('exact divisibility: six pages with interval 3 previews 2 PDFs and a 3-page final PDF', () => {
    const page = renderSplitOptions(6);
    page.selectMode('interval');
    page.setInterval('3');
    assert.equal(page.previewText(), '将生成 2 个PDF文件（最后一个文件：3 页）');
});

test('interval 1 previews one PDF per page', () => {
    const page = renderSplitOptions(5);
    page.selectMode('interval');
    page.setInterval('1');
    assert.equal(page.previewText(), '将生成 5 个PDF文件（最后一个文件：1 页）');
});

test('uneven final group: ten pages with interval 4 previews 3 PDFs and a 2-page final PDF', () => {
    const page = renderSplitOptions(10);
    page.selectMode('interval');
    page.setInterval('4');
    assert.equal(page.previewText(), '将生成 3 个PDF文件（最后一个文件：2 页）');
});

test('selecting interval mode previews immediately using the default interval 1', () => {
    const page = renderSplitOptions(5);
    assert.equal(page.previewVisible(), false);
    page.selectMode('interval');
    assert.equal(page.previewVisible(), true);
    assert.equal(page.previewText(), '将生成 5 个PDF文件（最后一个文件：1 页）');
});

test('invalid interval input clears the preview', () => {
    const page = renderSplitOptions(5);
    page.selectMode('interval');
    page.setInterval('2');
    assert.equal(page.previewVisible(), true);

    for (const invalid of ['', '0', '-1', '6', '2.5', 'abc']) {
        page.setInterval(invalid);
        assert.equal(page.previewVisible(), false, `interval ${JSON.stringify(invalid)} should clear the preview`);
        assert.equal(page.previewText(), '');
    }

    page.setInterval('3');
    assert.equal(page.previewVisible(), true);
    assert.equal(page.previewText(), '将生成 2 个PDF文件（最后一个文件：2 页）');
});

test('changing split mode clears stale previews', () => {
    const page = renderSplitOptions(5);
    page.selectMode('interval');
    page.setInterval('2');
    assert.equal(page.previewVisible(), true);

    page.selectMode('single');
    assert.equal(page.previewVisible(), false);
    assert.equal(page.previewText(), '');

    page.selectMode('interval');
    assert.equal(page.previewVisible(), true);
    assert.equal(page.previewText(), '将生成 3 个PDF文件（最后一个文件：1 页）');

    page.selectMode('custom');
    assert.equal(page.previewVisible(), false);
    assert.equal(page.previewText(), '');
});

test('zero-page document never shows a preview', () => {
    const page = renderSplitOptions(0);
    page.selectMode('interval');
    assert.equal(page.previewVisible(), false);
    page.setInterval('1');
    assert.equal(page.previewVisible(), false);
});

test('existing submit validation and mode wiring are unchanged', () => {
    const page = renderSplitOptions(5);
    page.selectMode('interval');
    page.setInterval('2');
    assert.equal(page.submit().defaultPrevented, false);

    page.setInterval('0');
    const blocked = page.submit();
    assert.equal(blocked.defaultPrevented, true);
    assert.equal(page.alerts.length, 1);
    assert.match(page.alerts[0], /大于0/);

    page.selectMode('custom');
    const customBlocked = page.submit();
    assert.equal(customBlocked.defaultPrevented, true);
    assert.match(page.alerts[1], /请输入有效的页面范围/);
});
