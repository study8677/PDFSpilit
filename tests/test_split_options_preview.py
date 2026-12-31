"""Offline checks for the interval-split output preview template.

The preview behaviour itself is exercised by tests/test_split_options_preview.mjs,
which runs the template's inline JavaScript against a fake DOM. This file covers
the Flask/Jinja side: rendering split_options.html and verifying that the page
count is bound into the script and that the preview markup is present.

Run with: pytest tests/test_split_options_preview.py
"""
from pathlib import Path

import pytest
from flask import Flask, render_template

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / 'pdfSplit' / 'templates'


def render_split_options(num_pages):
    app = Flask(__name__, template_folder=str(TEMPLATE_DIR))
    # The template calls url_for('split_pdf') and url_for('index'); register the
    # endpoints so rendering does not depend on the real app.
    app.add_url_rule('/split', 'split_pdf', lambda: '')
    app.add_url_rule('/', 'index', lambda: '')
    with app.test_request_context('/split-options/doc.pdf'):
        return render_template('split_options.html', filename='doc.pdf', num_pages=num_pages)


def extract_inline_script(html):
    start = html.index('<script>') + len('<script>')
    end = html.index('</script>', start)
    return html[start:end]


@pytest.mark.parametrize('num_pages', [5, 6, 10, 0])
def test_preview_element_is_present_and_hidden_by_default(num_pages):
    html = render_split_options(num_pages)
    index = html.index('id="intervalPreview"')
    snippet = html[index - 40:index + 220]
    assert 'id="intervalPreview"' in html
    assert 'hidden' in snippet
    assert 'aria-live="polite"' in snippet


def test_page_count_is_bound_into_inline_script():
    html = render_split_options(5)
    script = extract_inline_script(html)
    assert 'const totalPages = 5;' in script


def test_page_count_binding_matches_rendered_page_total():
    for num_pages in (5, 6, 10):
        html = render_split_options(num_pages)
        assert f'总页数: <strong>{num_pages}</strong>页' in html
        assert f'max="{num_pages}"' in html


def test_preview_script_mirrors_backend_grouping():
    script = extract_inline_script(render_split_options(5))
    # Mirrors app.py's `for i in range(0, num_pages, interval)` grouping and the
    # min(i + interval, num_pages) page count for the final PDF.
    assert 'Math.ceil(pages / interval)' in script
    assert 'pages - (fileCount - 1) * interval' in script
    assert 'intervalPreview' in script
    assert '将生成' in script and '最后一个文件' in script
