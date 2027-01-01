import io
import tempfile
import unittest
import zipfile
from pathlib import Path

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
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            uploads = root / 'uploads'
            uploads.mkdir()
            app.config.update(TESTING=True, UPLOAD_FOLDER=str(uploads), OUTPUT_FOLDER=str(root / 'outputs'))
            writer = PdfWriter()
            for _ in range(5):
                writer.add_blank_page(width=100, height=100)
            with (uploads / 'sample.pdf').open('wb') as file:
                writer.write(file)
            response = app.test_client().post('/split', data={
                'filename': 'sample.pdf', 'split_type': 'custom', 'page_ranges': '5, 1 - 2, 2'
            })
            self.assertEqual(response.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
                self.assertEqual([len(PdfReader(io.BytesIO(archive.read(f'range_{i}.pdf'))).pages)
                                  for i in (1, 2, 3)], [1, 2, 1])


if __name__ == '__main__':
    unittest.main()
