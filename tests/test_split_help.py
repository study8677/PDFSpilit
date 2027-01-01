from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PyPDF2 import PdfWriter
from pdfSplit.app import app


class Elements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = Counter()
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids[attrs['id']] += 1
        if tag == 'input' and 'name' in attrs:
            self.fields[attrs['name']] = attrs


class SplitHelpTest(unittest.TestCase):
    def test_help_references_are_unique_and_match_fields(self):
        with TemporaryDirectory() as uploads, patch.dict(app.config, {'UPLOAD_FOLDER': uploads}):
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            with (Path(uploads) / 'sample.pdf').open('wb') as pdf:
                writer.write(pdf)
            response = app.test_client().get('/split-options/sample.pdf')
            self.assertEqual(response.status_code, 200)
            parser = Elements()
            parser.feed(response.get_data(as_text=True))
        for field, help_id in [('page_ranges', 'page-ranges-help'), ('interval', 'interval-help')]:
            self.assertEqual(parser.fields[field].get('aria-describedby'), help_id)
            self.assertEqual(parser.ids[help_id], 1)


if __name__ == '__main__':
    unittest.main()
