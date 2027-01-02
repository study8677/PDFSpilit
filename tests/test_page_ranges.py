import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PyPDF2 import PdfReader, PdfWriter
from pdfSplit.app import app, parse_page_ranges


class PageRangeTests(unittest.TestCase):
    def test_delimiter_spaces_preserve_groups_and_order(self):
        for value in ('1-3,5', '1-3, 5', '1 - 3, 5'):
            self.assertEqual(parse_page_ranges(value), [(1, 3), (5, 5)])
        self.assertEqual(parse_page_ranges('5, 1-2, 2'), [(5, 5), (1, 2), (2, 2)])

    def test_rejects_malformed_ranges(self):
        for value in ('1 2', '1, ,3', '1- -3', '1 0-12', ''):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_page_ranges(value)

    def test_split_produces_one_pdf_per_group(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(app.config):
            root = Path(directory)
            uploads = root / 'uploads'
            uploads.mkdir()
            app.config.update(TESTING=True, UPLOAD_FOLDER=str(uploads), OUTPUT_FOLDER=str(root / 'outputs'))
            writer = PdfWriter()
            for width in range(101, 106):
                writer.add_blank_page(width=width, height=100)
            with (uploads / 'sample.pdf').open('wb') as file:
                writer.write(file)
            response = app.test_client().post('/split', data={
                'filename': 'sample.pdf', 'split_type': 'custom', 'page_ranges': '5, 1 - 2, 2'
            })
            self.assertEqual(response.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
                self.assertEqual([
                    [int(page.mediabox.width) for page in PdfReader(io.BytesIO(archive.read(f'range_{i}.pdf'))).pages]
                    for i in (1, 2, 3)
                ], [[105], [101, 102], [102]])


if __name__ == '__main__':
    unittest.main()
